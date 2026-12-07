---
title: Preparing documents for RAG
minutes: 30
objectives:
  - Describe the ingestion half of a retrieval-augmented generation pipeline
  - Choose a parser for plain text, layout-heavy and multimodal documents
  - Choose a chunking strategy and its parameters (fixed-size, hierarchical, semantic, none, custom)
  - Extract and attach metadata that enables filtering, citations and access control
key_points:
  - "Ingestion: load, parse, chunk, add metadata, embed, index; queries: embed, retrieve (filter, rerank), augment the prompt, generate with citations"
  - "Bedrock Knowledge Bases parse with the default text parser, the Bedrock Data Automation parser or a foundation model parser; advanced parsers keep tables and figures meaningful"
  - "Chunking: default (~300 tokens, sentence-aware), fixed-size (max tokens + overlap %), hierarchical (match small children, return larger parents), semantic (split where meaning changes; FM cost), none, or custom with a Lambda function"
  - "Smaller chunks retrieve precisely but lose context; larger chunks keep context but dilute similarity; overlap protects ideas that cross boundaries"
  - "Metadata (source, product, version, date, access group) lives in <file>.metadata.json next to each S3 document and drives filters, citations and freshness"
pretest: [gd-chunking-why, gd-hierarchical-chunking]
labs: [rag-retrieval]
---

Retrieval-augmented generation (RAG) gives a foundation model the right facts at the right
moment: you retrieve passages relevant to the question from your own documents and put them in
the prompt. The model answers from those passages and can cite them. The quality of a RAG
system is decided mostly in **ingestion**: if the right passage was never parsed, chunked and
indexed well, no model can answer from it.

```mermaid
flowchart LR
  subgraph Ingestion
    D[Documents<br/>S3, web, wikis] --> P[Parse] --> C[Chunk] --> M[Add metadata] --> E[Embed] --> V[(Vector index)]
  end
  subgraph Query
    Q[Question] --> QE[Embed] --> R[Retrieve<br/>filter, rerank] --> A[Augment prompt] --> G[Generate<br/>with citations]
  end
  V --> R
```

Amazon Bedrock **Knowledge Bases** run the ingestion pipeline for you: connect a data source (S3,
a web crawler, Confluence, SharePoint, Salesforce or a custom source), choose a parser, a
chunking strategy, an embedding model and a vector store, and start an **ingestion job**. You
can also build the same pipeline yourself with Lambda, Glue or SageMaker Processing and any
vector store, which is what the RAG lab does.

## Parsing

Parsing turns files into text (and sometimes images) the pipeline can chunk:

| Parser in Bedrock Knowledge Bases | Handles | Notes |
|---|---|---|
| **Default parser** | Text from common formats (PDF, Word, HTML, Markdown, text, CSV, Excel) | Fast and cheap; tables and figures can come out garbled |
| **Amazon Bedrock Data Automation** | Layout, tables, figures, images, audio and video | Converts rich content into structured text; extra cost |
| **Foundation model as parser** | Complex layouts, with your own parsing instructions | Most flexible; FM cost per page |

Outside Knowledge Bases, **Amazon Textract** extracts text, forms and tables from scanned
documents, and **Amazon Transcribe** turns audio into text. Keep structure: headings, lists and
tables converted to Markdown help both chunking and the model.

## Chunking

Chunk size is a trade-off:

- **Smaller chunks** match a question precisely, but may lack the context needed to answer.
- **Larger chunks** carry context, but mix topics, which dilutes similarity and wastes prompt
  tokens.
- **Overlap** repeats a little text between neighboring chunks, so an idea that crosses a
  boundary is still retrievable.

Strategies available in Bedrock Knowledge Bases:

| Strategy | How it splits | Parameters | Best for |
|---|---|---|---|
| **Default** | About 300 tokens, respecting sentence boundaries | (none) | A sensible start |
| **Fixed-size** | A maximum number of tokens per chunk | Max tokens, overlap percentage | Uniform documents; full control |
| **Hierarchical** | Small child chunks nested in larger parent chunks | Parent and child max tokens, overlap tokens | Precise matching *and* enough context: children are matched, parents returned |
| **Semantic** | Where the meaning between neighboring sentences changes most | Max tokens, buffer size, breakpoint percentile threshold | Documents whose topics shift irregularly; costs FM calls during ingestion |
| **No chunking** | Each file is one chunk | (none) | Documents you pre-split yourself, such as FAQ entries |
| **Custom (Lambda)** | Your code, during ingestion | Your logic | Domain rules, such as one chunk per contract clause or table row |

```question
id: gd-q-faq-chunking
prompt: A knowledge source consists of 20,000 FAQ entries, each a short question with its answer, already stored as one file per entry. Which chunking strategy fits best?
choices:
  - text: No chunking, because each file is already one self-contained unit
    correct: true
  - text: Semantic chunking
    why: Splitting short, single-topic entries adds cost and can separate questions from their answers.
  - text: Fixed-size chunks of 20 tokens
    why: Tiny chunks would split answers mid-sentence.
  - text: Hierarchical chunking with 8,000-token parents
explanation: When documents are already small and self-contained, keep each one whole.
```

:::tip Tune chunking with data, not intuition
Build a small evaluation set of real questions with the passages that answer them, then compare
chunking settings on **retrieval recall@k** (is the right passage in the top k?) and **MRR**
(how high does it rank?). The evaluation module and the RAG lab show how.
:::

## Metadata

Metadata turns a pile of chunks into something you can filter, cite and govern:

- **Source** (URI, title, section): for citations and for debugging bad answers.
- **Scope** (product, version, region, language, tenant): to filter retrieval to what applies
  to this user.
- **Time** (published, effective date, expiry): for freshness and for removing outdated content.
- **Access** (department, classification, group): to enforce who may retrieve what.

For an S3 data source, Bedrock Knowledge Bases read a sidecar file named after the document. For
`s3://support-docs/router-x/setup-guide.pdf` it is `setup-guide.pdf.metadata.json` in the same
folder:

```json
{
  "metadataAttributes": {
    "product": "router-x",
    "version": 2,
    "language": "en",
    "doc_type": "setup-guide"
  }
}
```

At query time a **retrieval filter** such as
`{"andAll": [{"equals": {"key": "product", "value": "router-x"}}, {"greaterThanOrEquals": {"key": "version", "value": 2}}]}`
restricts the search. Metadata can be extracted with rules (paths, file names, document
properties), with Amazon Comprehend (entities, language) or with an FM prompted to return
structured fields.

```card
id: gd-c-metadata-sidecar
front: How do you attach metadata to S3 documents in a Bedrock knowledge base?
back: With a sidecar file named <document>.metadata.json containing metadataAttributes, stored next to the document.
```

## Keeping the index healthy

- **Sync regularly.** Ingestion jobs re-process only added, changed and deleted documents. Run
  them on a schedule or when files change.
- **Remove outdated content.** Old versions that stay indexed produce confidently wrong answers.
- **Deduplicate.** Ten copies of the same page fill the top-k results with one passage.
- **Protect sensitive data.** Redact personal data before indexing, or restrict it with metadata
  filters; anything indexed can end up in an answer.
- **Check the parse.** Sample parsed chunks: empty chunks, garbled tables and repeated boilerplate
  are easy to spot and expensive to ignore.

```question
id: gd-q-stale-docs
prompt: A RAG assistant sometimes quotes a pricing policy that was replaced three months ago. Both versions are in the knowledge base's S3 data source. What is the best fix?
choices:
  - text: Remove or archive the outdated document, sync the knowledge base, and add effective-date metadata so retrieval can filter to current documents
    correct: true
  - text: Lower the temperature
    why: Temperature does not change which passages are retrieved.
  - text: Fine-tune the model on the new policy
    why: The old document would still be retrieved and quoted.
  - text: Increase the number of retrieved chunks
    why: More results would include both versions even more often.
explanation: RAG answers come from what is indexed. Content lifecycle (removing, versioning and filtering documents) is part of operating a knowledge base.
```

```reflect
prompt: Your RAG assistant answers "I don't know" for questions whose answers are in long technical manuals with many tables. Describe what you would inspect and change in the ingestion pipeline.
answer: "Inspect the parsed chunks for those manuals: tables may be garbled by the default parser, so switch to Bedrock Data Automation or an FM parser that converts tables to Markdown. Check chunk sizes: small fixed-size chunks may split tables and headings from their content; try hierarchical chunking (children matched, parents returned) or structure-aware custom chunking. Add metadata (manual, section, product) for filtering. Then measure retrieval recall on a set of real questions before and after each change."
```
