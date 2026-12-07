# RAG retrieval with S3 Vectors

The HR, IT and finance teams want an assistant that answers questions from their policies in
`docs/`. A RAG application is only as good as its retrieval: if the right passage isn't among
the chunks you pass to the model, the model can't answer, or it makes something up. So you
build the retrieval half first and **measure** it with the labeled questions in
`eval_questions.json` before anyone writes a prompt.

```mermaid
flowchart LR
  D[docs/*.md] --> C[chunk<br/>size + overlap] --> E[embed] --> V[(S3 Vectors index<br/>vector + doc, category, text)]
  Q[question] --> QE[embed] --> R[query_vectors<br/>top k, filter] --> V
  R --> M[hit rate@k, MRR]
```

Complete the **TODOs** in `rag.py`:

1. **`chunk`** - fixed-size chunks of `CHUNK_SIZE` words, each repeating the last `OVERLAP`
   words of the previous one, so a sentence that crosses a boundary is whole in one chunk.
2. **`create_index` and `index_chunks`** - declare `text` as **non-filterable** metadata, and store
   each vector with its document, category and text.
3. **`retrieve`** - an optional **metadata filter** on the category.
4. **`retrieval_metrics`** - **hit rate@k**: the share of questions with a relevant chunk in the
   top k. **MRR**: the average of 1 / rank of the first relevant chunk.

Click **Build and evaluate**. The script rebuilds the index and prints the rank of the first
relevant chunk for each question, then the scores. Then experiment: try `CHUNK_SIZE` 30, 40 and
100 with `OVERLAP` 0 and 10, and watch how the scores and the number of chunks change. Leave the
settings that work best and run the checks.

:::note What the emulator does and doesn't do
S3 Vectors runs in the emulator with the same API as in AWS: vector buckets, indexes, metadata
filters and similarity search. The emulator can't run an embedding model, so `embed()` is a
small local stand-in that hashes words and word pairs into a 512-dimensional vector: it matches
words, not meaning, so "car" doesn't find "vehicle". In AWS you would call an embedding model such
as Amazon Titan Text Embeddings V2 through `bedrock-runtime`, or let a Bedrock knowledge base do
the chunking, embedding and indexing for you. The workflow and the measurements stay the same.
:::

:::tip Exam angle
The index's dimension and distance metric must match the embedding model, and they, like the
non-filterable keys, can't change after the index is created. Metadata you want to filter on
(tenant, product, version, permissions) must be stored at ingestion. Measure retrieval with hit
rate or recall@k and MRR on a labeled set before tuning the prompt. Since November 2026, S3
Vectors also supports hybrid search (vector plus full-text) in a single query.
:::

**Explore:** run `retrieve()` for a question with a category filter that excludes the answer:
what comes back? And which question fails most often across chunking settings, and why?
