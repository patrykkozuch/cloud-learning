---
title: Optimizing retrieval for RAG
minutes: 30
objectives:
  - Tell retrieval failures from generation failures and measure retrieval with recall@k, precision@k and MRR
  - Tune embeddings, chunking and the vector index for recall, latency and cost
  - Apply hybrid search, metadata filters, reranking and query transformation, including in Bedrock knowledge bases
  - Assemble the retrieved context so the model uses it well
key_points:
  - "First check whether the right chunk was retrieved at all; if not, fix retrieval, if yes but the answer is wrong, fix the prompt or the model"
  - "Recall@k (or hit rate) asks whether a relevant chunk is in the top k; MRR rewards ranking it first; both need a labeled test set of questions and relevant chunks"
  - "Embeddings: one model for queries and documents, the right dimension, domain fit; chunking: size, overlap and structure; index: HNSW parameters trade recall against latency"
  - "Hybrid search finds exact terms, metadata filters restrict scope, rerankers reorder candidates, query decomposition splits multi-part questions"
  - "Pass fewer, better chunks: irrelevant context costs tokens and can make answers worse"
pretest: [gc-reranking, gc-hybrid]
labs: [rag-retrieval]
---

When a RAG application gives a bad answer, the generator usually gets the blame. Often the real
problem is upstream: the passage with the answer never reached the prompt. Retrieval
optimization starts with measuring that.

## Retrieval or generation?

```mermaid
flowchart TD
  Q[Bad answer] --> R{Was a relevant chunk<br/>in the retrieved context?}
  R -- no --> F1[Retrieval problem:<br/>parsing, chunking, embeddings,<br/>search, filters, k]
  R -- yes --> F2{Did the model use it?}
  F2 -- no --> F3[Generation problem:<br/>prompt, context order,<br/>too much context, model]
  F2 -- yes --> F4[Source content is wrong<br/>or outdated]
```

## Measuring retrieval

Build a **retrieval test set**: real questions, each labeled with the chunk (or document) IDs
that contain the answer. Then compute, over all questions:

| Metric | Question it answers |
|---|---|
| **Hit rate@k** | In what share of questions is at least one relevant chunk in the top k? |
| **Recall@k** | What share of all relevant chunks is in the top k? |
| **Precision@k** | What share of the top k is relevant? |
| **MRR** (mean reciprocal rank) | How high is the first relevant chunk? 1 / rank, averaged |
| **nDCG** | Graded relevance, discounted by position |

```python
def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    return len(set(retrieved[:k]) & relevant) / len(relevant)

def reciprocal_rank(retrieved: list[str], relevant: set[str]) -> float:
    for rank, chunk_id in enumerate(retrieved, start=1):
        if chunk_id in relevant:
            return 1 / rank
    return 0.0
```

Amazon Bedrock **RAG evaluation jobs** add LLM-judged metrics for a knowledge base: for
retrieval only (context relevance, context coverage) or for retrieval and generation
(correctness, completeness, faithfulness, citation quality). The evaluation module covers them.

```question
id: gc-q-mrr
prompt: For three test questions, the first relevant chunk appears at ranks 1, 2 and 4. What is the mean reciprocal rank (MRR)?
choices:
  - text: About 0.58
    correct: true
  - text: About 2.33
    why: That is the mean rank, not the mean reciprocal rank.
  - text: "1.0"
  - text: About 0.25
explanation: (1/1 + 1/2 + 1/4) / 3 = 1.75 / 3 ≈ 0.58. Higher is better; 1.0 means the first result is always relevant.
```

## The levers

| Stage | Lever | Watch out for |
|---|---|---|
| Parsing | Extract tables, headings and figures correctly (Bedrock Data Automation or an FM parser for complex PDFs) | Garbage in, garbage retrieved |
| Chunking | Size, overlap, structure-aware or hierarchical chunks | Too small loses context, too large dilutes the vector |
| Embeddings | Same model for queries and documents; right dimension; multilingual or domain-specific model; fine-tuned embeddings for jargon | A model change means re-embedding everything |
| Index | HNSW `m`, `ef_construction`, `ef_search` (more means better recall, more memory or latency); exact search for small sets | Approximate search can miss neighbors |
| Search | Hybrid (keyword + vector); metadata filters (version, product, tenant, permissions) | Filters must be stored as metadata at ingestion |
| Query | Rewriting, decomposition into sub-queries, hypothetical answer embeddings (HyDE) | Extra model calls add latency |
| Ranking | Rerank a larger candidate set (25-50) and keep the best few | Reranking adds a model call |
| Context | k, order, deduplication, citations | More context is not better context |

### Embedding choices

- **Dimensions:** Amazon Titan Text Embeddings V2 outputs 256, 512 or 1,024 dimensions;
  smaller vectors (or binary embeddings where the store supports them) cut storage and speed
  up search for a small loss of quality. Measure recall before switching.
- **Normalization:** normalized vectors make cosine similarity and dot product equivalent.
- **Asymmetric models** expect different prefixes or input types for queries and documents;
  follow the model's convention.
- **Domain fit:** if general embeddings don't understand your vocabulary, try a different
  model, fine-tune an embedding model on query-passage pairs, or add hybrid search and query
  expansion.

## Retrieval settings in Bedrock knowledge bases

```python
import boto3

kb = boto3.client("bedrock-agent-runtime")
response = kb.retrieve(
    knowledgeBaseId=KB_ID,
    retrievalQuery={"text": "How do I reset the XJ-2201 router?"},
    retrievalConfiguration={"vectorSearchConfiguration": {
        "numberOfResults": 25,                       # candidates for the reranker
        "overrideSearchType": "HYBRID",              # keyword + vector
        "filter": {"equals": {"key": "product_version", "value": "4"}},
        "rerankingConfiguration": {
            "type": "BEDROCK_RERANKING_MODEL",
            "bedrockRerankingConfiguration": {
                "modelConfiguration": {"modelArn": RERANK_MODEL_ARN},
                "numberOfRerankedResults": 5,        # what reaches the prompt
            },
        },
    }},
)
for result in response["retrievalResults"]:
    print(round(result["score"], 3), result["content"]["text"][:80])
```

- `implicitFilterConfiguration` lets a model derive metadata filters from the question.
- `RetrieveAndGenerate` adds generation, with **query decomposition** in its orchestration
  configuration for multi-part questions.
- The managed knowledge base offers hybrid search, reranking and **agentic retrieval**
  (`AgenticRetrieveStream`) for multi-hop questions without these settings.

```question
id: gc-q-index-recall
prompt: An OpenSearch vector index using HNSW returns results quickly, but recall@10 measured against exact search is only 0.85. Which change raises recall, at some cost in latency?
choices:
  - text: Increase ef_search (the size of the candidate list explored at query time)
    correct: true
  - text: Decrease the embedding dimension
    why: Smaller vectors usually lower quality slightly; they don't fix the approximate search.
  - text: Reduce the number of shards
  - text: Lower the generation model's temperature
    why: Temperature affects generation, not retrieval.
explanation: HNSW explores a neighbor graph; exploring more candidates (ef_search, and a denser graph with higher m) finds more of the true nearest neighbors.
```

## Assembling the context

- Pass the **few best** chunks (often 3-8), not everything retrieved. Irrelevant passages cost
  tokens, slow responses and can mislead the model.
- Models tend to use the **beginning and end** of a long context more reliably than the middle,
  so put the most relevant chunks first.
- **Deduplicate** overlapping chunks and keep **source metadata** so the answer can cite them.
- Tell the model to answer **only from the context** and to say when the answer is missing.

```card
id: gc-c-retrieval-metrics
front: How do recall@k and MRR differ?
back: Recall@k measures how many relevant chunks are in the top k results. MRR averages 1 / rank of the first relevant chunk, rewarding putting it at the top.
```

```card
id: gc-c-rerank
front: Why rerank retrieved chunks?
back: A reranker scores each query-passage pair jointly, which is more accurate than vector similarity; retrieve 25-50 candidates, rerank, and keep the top few for the prompt.
```

```reflect
prompt: A RAG assistant over 40,000 product manuals has hit rate@5 of 0.62. Exact part numbers are often missed, answers mix product generations, and the right chunk is frequently ranked 8-20. Propose changes in the order you would try them, and how you'd confirm each one helped.
answer: "Add product generation as metadata and filter on it; switch to hybrid search for part numbers; retrieve 30 candidates and rerank to the top 5; then revisit chunking (structure-aware chunks per procedure) and the embedding model. After each change, re-run the same labeled test set and compare hit rate@5, recall@5 and MRR, then check end-to-end answer quality with a RAG evaluation job."
```
