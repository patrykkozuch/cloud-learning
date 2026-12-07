---
title: Vector stores on AWS
minutes: 30
objectives:
  - Explain exact and approximate nearest neighbor search, and the HNSW and IVF index types
  - Compare OpenSearch Service, Aurora and RDS with pgvector, S3 Vectors, MemoryDB and ElastiCache, Neptune Analytics and DocumentDB for vector workloads
  - Configure a vector index (dimensions, distance metric, metadata) to match the embedding model and the queries
  - Scale a vector store for volume, latency and cost
key_points:
  - "Exact search compares the query with every vector; approximate (ANN) indexes such as HNSW (graph, memory-hungry, fast, high recall) and IVF (clusters, less memory) trade a little recall for speed"
  - "OpenSearch Service and OpenSearch Serverless: k-NN plus keyword (hybrid) search at scale; Aurora/RDS PostgreSQL with pgvector: vectors next to relational data with SQL filters"
  - "S3 Vectors: lowest-cost, durable vector storage with sub-second queries, up to 2 billion vectors per index; MemoryDB and ElastiCache: in-memory, single-digit-millisecond latency"
  - "Neptune Analytics enables GraphRAG; DocumentDB adds vector search to JSON documents; all of these can back Bedrock Knowledge Bases or custom RAG"
  - "The index's dimension and distance metric must match the embedding model; filterable metadata enables per-tenant, per-product or access-control filtering"
pretest: [gd-opensearch-hybrid, gd-s3-vectors]
labs: [rag-retrieval]
---

Once text is embedded, you need somewhere to store the vectors and a fast way to find the
nearest ones to a query. That is a **vector store**. The exam asks you to configure scalable
vector databases for AI applications "based on specifications", so the skill is matching
requirements (scale, latency, cost, filtering, existing systems) to the right service.

## How vector search works

**Exact (flat) search** compares the query vector with every stored vector. It is perfectly
accurate and fine for tens of thousands of vectors, but it grows linearly with the data.

**Approximate nearest neighbor (ANN)** indexes find *almost* the closest vectors much faster:

| Index | Idea | Trade-offs | Tuning knobs |
|---|---|---|---|
| **HNSW** (hierarchical navigable small world) | A layered graph; search hops from neighbor to neighbor toward the query | Fast and high recall; uses a lot of memory; slower to build | `M` (links per node), `ef_construction`, `ef_search` (higher means better recall but slower) |
| **IVF** (inverted file) | Cluster the vectors; search only the clusters nearest the query | Less memory; needs a training step; recall depends on clusters probed | number of lists, `nprobes` |
| **Quantization** (scalar, binary, product) | Store compressed vectors | Much less memory and storage; some recall loss | bits per dimension; often combined with re-scoring |

**Recall** here means: of the true nearest neighbors, how many the index returned. You trade
recall against latency and cost.

```question
id: gd-q-recall-tuning
prompt: An HNSW-based index occasionally misses relevant chunks that an exact search finds. Latency has headroom. Which change most directly improves recall?
choices:
  - text: Increase ef_search (the size of the candidate list explored at query time)
    correct: true
  - text: Reduce the vector dimensions
    why: Smaller vectors usually reduce accuracy a little.
  - text: Switch to a smaller embedding model
  - text: Lower the number of results requested
    why: Asking for fewer results doesn't make the index find better ones.
explanation: ef_search controls how widely the graph is explored per query. Higher values find more of the true nearest neighbors at the cost of latency.
```

## Vector stores on AWS

| Service | Strengths | Choose it when |
|---|---|---|
| **Amazon OpenSearch Service** (managed clusters) and **OpenSearch Serverless** (vector search collections) | k-NN with HNSW or IVF (Faiss and Lucene engines), **hybrid search** combining BM25 keywords and vectors, filtering, aggregations, quantization and disk-based modes; Serverless scales capacity units for you | Large-scale, low-latency semantic or hybrid search; you already use OpenSearch |
| **Aurora PostgreSQL / RDS for PostgreSQL with pgvector** | Vectors in a table column, HNSW or IVFFlat indexes, joined and filtered with SQL in the same transaction | Vectors belong next to relational data; moderate scale; SQL skills |
| **Amazon S3 Vectors** | Vector buckets and indexes with durable, very low-cost storage; sub-second queries (around 100 ms when frequent); up to 2 billion vectors per index; metadata filtering; hybrid search with BM25 full-text matching since November 2026 | Huge corpora queried infrequently or with relaxed latency; cost first |
| **Amazon MemoryDB**, **Amazon ElastiCache** (Valkey) vector search | In-memory, single-digit-millisecond latency, high throughput and recall | Real-time apps (recommendations, fraud, semantic caching) where the data fits in memory |
| **Amazon Neptune Analytics** | Graph analytics plus vector search | GraphRAG: retrieval that follows relationships between entities |
| **Amazon DocumentDB** | Vector search in JSON document collections | The application's data is already in DocumentDB |

Amazon Bedrock Knowledge Bases can create and manage the index for you in several of these
(OpenSearch Serverless, OpenSearch managed clusters, Aurora PostgreSQL, Neptune Analytics and S3
Vectors) and also support third-party stores such as Pinecone, MongoDB Atlas and Redis Enterprise
Cloud.

:::exam Reading vector store scenarios
*Lowest cost, billions of vectors, infrequent queries* → S3 Vectors.
*Keyword plus semantic (hybrid) search at low latency and scale* → OpenSearch. (S3 Vectors
gained hybrid search in November 2026, after the exam guide was written; choose it for hybrid
search when cost matters more than latency.)
*Already on PostgreSQL, SQL filters, transactional* → pgvector.
*Single-digit milliseconds, in-memory* → MemoryDB or ElastiCache.
*Relationships between entities, GraphRAG* → Neptune Analytics.
:::

## Configuring an index

Whatever the service, the index must be configured to match the data:

- **Dimension** equal to the embedding model's output (for example 512 for Titan V2 at 512).
  A mismatch fails on insert.
- **Distance metric** the model was trained for: cosine, dot product (inner product) or
  Euclidean.
- **Metadata:** which attributes can be **filtered** (product, tenant, language, date, access
  group) and which are only **returned** with results (the chunk text, the source URL). In S3
  Vectors, keys you only return can be declared non-filterable, which leaves room for more
  filterable metadata.
- **Index type and parameters** (HNSW `M`, `ef_construction`; IVF lists) where the service
  exposes them.

An S3 Vectors index created with boto3:

```python
s3v = boto3.client("s3vectors")
s3v.create_vector_bucket(vectorBucketName="support-kb")
s3v.create_index(
    vectorBucketName="support-kb", indexName="articles",
    dataType="float32", dimension=512, distanceMetric="cosine",
    metadataConfiguration={"nonFilterableMetadataKeys": ["text"]},
)
s3v.put_vectors(vectorBucketName="support-kb", indexName="articles", vectors=[
    {"key": "kb-101#3", "data": {"float32": vector},
     "metadata": {"product": "router-x", "version": "2", "text": chunk_text}},
])
hits = s3v.query_vectors(
    vectorBucketName="support-kb", indexName="articles",
    queryVector={"float32": query_vector}, topK=5,
    filter={"product": {"$eq": "router-x"}},
    returnMetadata=True, returnDistance=True,
)
```

```card
id: gd-c-index-config
front: Which settings of a vector index must match the embedding model?
back: The dimension (vector length) and the distance metric the model was trained for (cosine, dot product or Euclidean).
```

## Scaling and cost

| Concern | Levers |
|---|---|
| Memory and cost | Fewer dimensions, quantization, disk-based or S3-backed storage, S3 Vectors for cold data |
| Query latency | In-memory stores, HNSW, more replicas (OpenSearch) or read replicas (Aurora), filters that shrink the search space |
| Write throughput | Batch inserts (for example `put_vectors` with many vectors per call), bulk indexing, more shards |
| Multi-tenancy | A tenant attribute filtered on every query, or one index per tenant for strict isolation |
| Very large corpora | Tiering: hot recent data in OpenSearch, the long tail in S3 Vectors (OpenSearch can use S3 Vectors as its vector engine) |

```question
id: gd-q-tenant
prompt: A SaaS RAG application stores the documents of 300 customers in one vector index. Each customer must only ever retrieve its own documents. Which TWO measures implement this?
type: multi
choices:
  - text: Store a tenant ID as filterable metadata on every vector
    correct: true
  - text: Apply a tenant filter on every query, set by the server from the authenticated user, not from the prompt
    correct: true
  - text: Ask the model in the system prompt to ignore other customers' documents
    why: Instructions are not access control; retrieved text from other tenants would already be in the prompt.
  - text: Increase the number of results so the right documents are always included
  - text: Use a larger embedding dimension
explanation: Isolation must be enforced in retrieval, server-side. For stricter isolation, give each tenant its own index or knowledge base.
```

```reflect
prompt: Compare S3 Vectors and OpenSearch Serverless for a RAG application with 800 million chunks, used by an internal team about 2,000 times a day. Which would you choose and what would change your mind?
answer: "S3 Vectors fits well: hundreds of millions of vectors, a light query load and sub-second latency requirements favor its low-cost storage over keeping an OpenSearch index hot. I would switch to (or add) OpenSearch if the application needed aggregations, rich text analysis, consistently low tens-of-milliseconds latency, or a much higher query rate. Hybrid keyword plus semantic search alone is no longer a reason, because S3 Vectors added it in November 2026. A tiered design is also possible, with OpenSearch using S3 Vectors underneath."
```
