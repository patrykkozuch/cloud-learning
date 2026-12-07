---
title: Knowledge bases, retrieval pipelines and agent state
minutes: 30
objectives:
  - Choose between managed knowledge bases, customer-managed knowledge bases, structured data knowledge bases and custom retrieval pipelines
  - Configure data sources, parsing, chunking, embeddings, metadata and ingestion
  - Pick a vector store for cost, latency and existing infrastructure
  - Store agent state and cache answers with the right AWS data services
key_points:
  - "Managed knowledge bases (June 2026) run vector storage, ingestion, hybrid search and reranking for you; customer-managed ones use a vector store you provide"
  - "Customer-managed stores: OpenSearch Serverless or managed clusters, Aurora PostgreSQL with pgvector, S3 Vectors, Neptune Analytics for GraphRAG, MongoDB Atlas, Pinecone, Redis Enterprise Cloud"
  - "Chunking can be fixed size, hierarchical, semantic, none, or custom through a Lambda function; advanced parsers handle tables and figures"
  - "Metadata files (document name plus .metadata.json) enable filters; ingestion jobs or direct document ingestion keep the index current"
  - "Structured data knowledge bases turn questions into SQL; durable agent state belongs in a database such as DynamoDB, with AgentCore Memory for conversations"
pretest: [pv-managed-kb, pv-hierarchical-chunking]
labs: [rag-retrieval]
---

Module 8 tuned retrieval quality. This lesson provisions the pieces behind it.

## Ways to provision retrieval

| Option | You manage | Fits |
|---|---|---|
| **Managed knowledge base** (Bedrock, GA June 2026) | Connections and settings only; a managed embedding model or your choice of Bedrock embedding model | Least operations; connectors for S3, SharePoint, Confluence, Google Drive, OneDrive, web crawling and ServiceNow |
| **Customer-managed knowledge base** | The vector store and its index, the embedding model, parsing and chunking | An existing vector store, index tuning, GraphRAG, specific data residency choices |
| **Structured data knowledge base** | A connection to Amazon Redshift (including tables in the Glue Data Catalog) | Questions answered by generated SQL: totals, filters, joins |
| **Custom retrieval pipeline** | Everything: embeddings, store, retrieval and reranking code | Your own embedding model on SageMaker AI, unusual sources, custom ranking logic |
| **Kendra-based knowledge base** | An Amazon Kendra index | Existing Kendra customers only; Kendra stopped accepting new customers in July 2026 |

```mermaid
flowchart LR
  SRC[(Documents<br/>S3, SharePoint, web)] --> PARSE[Parse<br/>text, tables, figures]
  PARSE --> CHUNK[Chunk<br/>fixed, hierarchical, semantic]
  CHUNK --> LAMBDA[Optional Lambda<br/>custom transformation]
  LAMBDA --> EMB[Embed<br/>Titan or Cohere]
  EMB --> VS[(Vector store)]
  Q[Question] --> RET[Retrieve<br/>filters, hybrid, rerank] --> VS
```

## Configuring ingestion

**Parsing.** The default parser extracts text. For PDFs and images with tables, charts and
figures, choose a **foundation model parser** or the **Bedrock Data Automation** parser, which
cost more per page but keep structure. Managed knowledge bases offer smart parsing, or send files
straight to a native multimodal embedding model.

**Chunking:**

| Strategy | How it works | Use when |
|---|---|---|
| Fixed size | A set number of tokens with an overlap percentage | Uniform prose; a sensible default |
| **Hierarchical** | Small child chunks are searched; their larger parent chunks are returned | Long structured documents where answers need surrounding context |
| **Semantic** | Splits where the meaning changes, using embeddings | Documents with very uneven sections; costs more to ingest |
| None | Each file is one chunk | Content already split, such as one FAQ entry per file |
| Custom (Lambda) | Your code chunks or enriches the content | Special formats, adding computed metadata |

**Embedding model.** Titan Text Embeddings V2 (256, 512 or 1,024 dimensions) or Cohere Embed
models. Changing the model or dimensions means re-ingesting everything, so decide early.

**Metadata.** For S3 sources, put a file named after the document plus `.metadata.json` next to
it, for example `policy-2026.pdf.metadata.json`:

```json
{"metadataAttributes": {"department": "finance", "year": 2026, "confidential": false}}
```

Retrieval can then filter, for example with
`{"andAll": [{"equals": {"key": "department", "value": "finance"}}, {"greaterThanOrEquals": {"key": "year", "value": 2025}}]}`.

**Keeping it current.** An **ingestion job** (`StartIngestionJob`) syncs a data source
incrementally: new, changed and deleted documents. `IngestKnowledgeBaseDocuments` adds or updates
specific documents directly, for example from an S3 event. Module 12 automates refreshes.

```question
id: pv-q-scanned-tables
prompt: A knowledge base over scanned supplier contracts returns poor answers about prices, which appear in tables inside the PDFs. Which change addresses the cause?
choices:
  - text: Use a foundation model or Bedrock Data Automation parser so tables and layout are extracted properly, then re-ingest
    correct: true
  - text: Increase the number of retrieved chunks
    why: More chunks of badly extracted text don't fix the extraction.
  - text: Lower the generation temperature
  - text: Switch to fixed-size chunking with no overlap
explanation: When content is lost at parsing time, no retrieval setting can recover it; advanced parsing keeps tables and figures usable.
```

## Choosing a vector store

| Store | Strengths | Watch out for |
|---|---|---|
| OpenSearch Serverless | No servers, vector plus text search for hybrid queries | A minimum capacity cost even when idle |
| OpenSearch Service managed cluster | Reuse an existing cluster, full tuning control | You operate the cluster |
| Aurora PostgreSQL with pgvector | Vectors next to relational data, SQL skills | Instance sizing (or Aurora Serverless v2) |
| **S3 Vectors** | Lowest cost for very large, infrequently queried collections | Higher latency than in-memory or OpenSearch stores |
| Neptune Analytics | GraphRAG over entities and relationships | Graph-specific modeling |
| MongoDB Atlas, Pinecone, Redis Enterprise Cloud | Existing third-party platforms | Credentials stored in Secrets Manager; data in a third-party service |

Outside knowledge bases, **DocumentDB** vector search keeps embeddings next to operational JSON
documents, and **ElastiCache** (Valkey) and **MemoryDB** offer in-memory vector search with the
lowest latency.

## Custom retrieval pipelines

Build your own when a knowledge base can't express what you need: an embedding model you
fine-tuned and host on SageMaker AI, fusion of several indexes, domain-specific reranking, or
sources without a connector. Typical parts are S3 events and EventBridge to trigger ingestion,
Step Functions or Lambda for parsing and embedding, OpenSearch or pgvector for storage, and the
Bedrock `Rerank` API for reranking. Frameworks such as LangChain and LlamaIndex help, but you own
the scaling, monitoring and security.

## Agent state and caching

| State | Where it belongs |
|---|---|
| Turns of the current conversation | AgentCore Memory short-term events, or the framework's session manager |
| Preferences and facts across conversations | AgentCore Memory long-term records |
| Business state (orders, claims, approvals) | DynamoDB or Aurora, read and written through tools; conditional writes make retries safe |
| Long multi-step processes with waits and human approval | Step Functions |
| Answers to frequently repeated questions | A **semantic cache** in ElastiCache for Valkey or MemoryDB, keyed by question embeddings |
| Files and reports | Amazon S3 |

```question
id: pv-q-semantic-cache
prompt: A support assistant receives thousands of near-identical questions a day ("How do I reset my password?"), and each one calls a large model. Which addition cuts cost and latency most directly?
choices:
  - text: A semantic cache that stores answers keyed by question embeddings in ElastiCache for Valkey and returns them for sufficiently similar questions
    correct: true
  - text: A larger model
  - text: More knowledge base chunks per request
    why: More context makes each call more expensive.
  - text: The Priority service tier
    why: Priority makes calls faster but more expensive.
explanation: Similar questions can reuse a stored answer when their embeddings are close, skipping retrieval and generation; set a similarity threshold and an expiry so answers stay correct.
```

```card
id: pv-c-kb-options
front: Managed, customer-managed or structured data knowledge base?
back: Managed - Bedrock runs storage, ingestion, hybrid search and reranking (least operations). Customer-managed - you provide and tune the vector store (OpenSearch, Aurora pgvector, S3 Vectors, Neptune Analytics, third parties). Structured data - questions become SQL against Redshift.
```

```card
id: pv-c-chunking
front: Which knowledge base chunking strategy fits which content?
back: Fixed size for uniform prose; hierarchical (search child, return parent) for long structured documents; semantic for uneven sections; none for pre-split files; a custom Lambda transformation for special formats or extra metadata.
```

```reflect
prompt: "An insurer wants an assistant over 2 million policy PDFs (with tables), a claims table in Redshift, and per-customer claim status. Sketch the retrieval and state design."
answer: "A knowledge base over the PDFs with a foundation model or Data Automation parser for tables, hierarchical chunking, metadata files for product line and year, and S3 Vectors or OpenSearch as the store depending on latency needs (or a managed knowledge base to avoid running a store). A structured data knowledge base for aggregate questions over the Redshift claims table. Per-customer claim status stays in DynamoDB behind a tool with least-privilege access. AgentCore Memory keeps conversation context, ingestion jobs run when new PDFs land, and a semantic cache handles frequent generic questions."
```
