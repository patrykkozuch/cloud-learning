---
title: Tokens, embeddings and text preparation
minutes: 30
objectives:
  - Explain tokens and why context limits, latency and cost are measured in them
  - Explain embeddings and similarity metrics, and what they are used for
  - Choose and configure an embedding model on Amazon Bedrock for text and for images
  - Prepare and augment text for generative AI without destroying what the model needs
key_points:
  - "Models read and write tokens (sub-word pieces, roughly 4 characters of English each); context windows, latency and on-demand prices are all counted in tokens"
  - "An embedding is a fixed-length vector of a text or image's meaning; similar inputs have nearby vectors, compared with cosine similarity, dot product or Euclidean distance"
  - "Queries and documents must be embedded with the same model and settings; changing the model means re-embedding everything"
  - "Titan Text Embeddings V2 offers 256, 512 or 1,024 dimensions and normalization; multimodal models (Titan Multimodal, Nova Multimodal) put images and text in one space"
  - "For LLMs, clean text lightly (keep stop words and natural sentences); augment scarce classes with paraphrases, back-translation and domain-aware synonyms, then review"
pretest: [gd-embedding-what, gd-tokens-cost]
labs: [rag-retrieval]
---

Generative AI applications run on two representations of text: **tokens**, which models read
and write, and **embeddings**, which let you search, compare and cluster content by meaning.
Preparing data for AI starts with understanding both.

## Tokens

A tokenizer splits text into **tokens**: whole words, sub-word pieces or single characters.
Common algorithms (byte-pair encoding, WordPiece, SentencePiece) learn a vocabulary from data, so
frequent words are one token and rare words are split:

```
"Tokenization isn't magic"  →  ["Token", "ization", " isn", "'t", " magic"]
```

As a rule of thumb, one token is about four characters of English text, or about three quarters
of a word. Other languages, code and numbers often need more tokens per word. Each model family
has its own tokenizer, so the same text can be a different number of tokens for different
models.

Tokens matter because everything is measured in them:

- **Context window:** the maximum number of tokens of input plus output a model can handle.
  Long documents must be retrieved in pieces (RAG) or summarized.
- **Latency:** generation produces output tokens one at a time; long answers take longer.
- **Cost:** on-demand Bedrock text models charge per input token and per output token, usually
  with output tokens costing more.
- **Limits:** `maxTokens` caps the output; embedding models cap input length.

## Embeddings

An **embedding model** turns an input into a fixed-length vector of numbers, for example 1,024
floats. Inputs with similar meaning produce vectors that are close together, even when they share
no words: "How do I reset my password?" lands next to "I forgot my login credentials".

```mermaid
flowchart LR
  T1["How do I reset<br/>my password?"] --> E[Embedding model]
  T2["I forgot my<br/>login credentials"] --> E
  T3["Quarterly revenue<br/>grew 12%"] --> E
  E --> V1["[0.12, −0.40, …]"]
  E --> V2["[0.10, −0.38, …]"]
  E --> V3["[−0.55, 0.21, …]"]
```

Closeness is measured with:

| Metric | Measures | Notes |
|---|---|---|
| Cosine similarity | Angle between vectors | The usual choice for text; ignores vector length |
| Dot product (inner product) | Angle and length | Equals cosine for unit-length (normalized) vectors; fastest |
| Euclidean (L2) distance | Straight-line distance | Common for images and some models |

Use the metric the embedding model was trained for, and configure the vector index with the same
one.

Embeddings power **semantic search and RAG** (find passages relevant to a question),
**clustering** (group support tickets by topic), **classification** (embeddings as features for a
small classifier), **deduplication** (near-identical documents have near-identical vectors),
**recommendations** and **anomaly detection** (items far from every cluster).

```card
id: gd-c-embedding
front: What is an embedding?
back: A fixed-length numeric vector representing the meaning of an input (text, image, audio); similar inputs produce nearby vectors.
```

## Embedding models on AWS

| Model (Amazon Bedrock) | Inputs | Notable options |
|---|---|---|
| Amazon Titan Text Embeddings V2 | Text, up to 8,192 tokens | 256, 512 or 1,024 dimensions; normalization; float or binary output |
| Cohere Embed (English, Multilingual) | Text | `input_type` distinguishes documents from queries; strong multilingual support |
| Amazon Titan Multimodal Embeddings G1 | Text and images | One vector space for both |
| Amazon Nova Multimodal Embeddings | Text, images, documents, video and audio | One vector space across modalities; several output dimensions |

Open-source embedding models from SageMaker JumpStart or Hugging Face can be hosted on SageMaker
AI endpoints when you need a specific model, offline batch embedding on your own instances, or
fine-tuning on domain data.

Choosing and configuring one:

- **Language and domain.** Multilingual content needs a multilingual model. Evaluate on *your*
  queries and documents; public leaderboards are only a starting point.
- **Dimensions.** More dimensions can capture more nuance but cost more memory, storage and
  search time. Titan V2 at 256 or 512 dimensions keeps most of the accuracy at a fraction of the
  storage.
- **Normalization.** Normalized vectors make cosine and dot product equivalent and let you use
  the faster metric.
- **Input limits.** Chunks must fit the model's maximum input.
- **Consistency.** Store the model ID and settings with the vectors. Queries must use the same
  model; a new model means re-embedding the corpus.
- **Volume.** Embed large corpora with Bedrock **batch inference**, which is cheaper than
  on-demand calls, and cache embeddings of unchanged documents.

```python
import json, boto3

bedrock = boto3.client("bedrock-runtime")
response = bedrock.invoke_model(
    modelId="amazon.titan-embed-text-v2:0",
    body=json.dumps({"inputText": "How do I reset my password?",
                     "dimensions": 512, "normalize": True}),
)
vector = json.loads(response["body"].read())["embedding"]   # 512 floats
```

```question
id: gd-q-asymmetric
prompt: With Cohere Embed on Bedrock, documents are embedded with `input_type` set to `search_document`. How should user questions be embedded at query time?
choices:
  - text: With the same model, and `input_type` set to `search_query`
    correct: true
  - text: With a different model that is better at short text
    why: Vectors from different models live in different spaces.
  - text: As `search_document`, exactly like the documents
    why: The model is trained to embed queries and documents slightly differently for retrieval; use the query type.
  - text: Questions don't need embeddings; use keyword search
explanation: Some embedding models are asymmetric. They distinguish queries from documents to improve retrieval, while keeping both in the same vector space.
```

## Preparing text for generative AI

Classic NLP pipelines lowercase, strip stop words and stem words. **Don't do that for LLMs and
modern embedding models**: they were trained on natural text and use every word. Preparation is
lighter and focuses on noise:

- Remove boilerplate (navigation menus, cookie banners, repeated headers and footers),
  markup and broken encoding.
- Normalize whitespace and Unicode, and keep meaningful structure (headings, lists, tables as
  Markdown).
- Detect the language and route or filter accordingly.
- Remove exact and near duplicates (embeddings or MinHash make near duplicates easy to find).
- Remove or mask personal data that the application must not expose (last lesson of this module).

### Domain-specific augmentation

When examples are scarce, for a rare class or a new product, augmentation creates realistic
variants while keeping the label correct:

| Technique | How | Watch out for |
|---|---|---|
| Paraphrasing with an LLM | Ask a model on Bedrock to rewrite examples in different words | Check that meaning and label stay the same |
| Back-translation | Translate to another language and back with Amazon Translate | Technical terms may be mangled |
| Synonym replacement | Swap words using a **domain** vocabulary | General synonyms can change technical meaning ("bus" in IT vs transport) |
| Synthetic generation | Generate new examples from a template or an LLM | Keep a human-reviewed sample; don't let synthetic data dominate |
| Noise injection | Add realistic typos, abbreviations, casing | Mirror what real users type |

For images, augmentation means flips, crops, rotations, color and brightness changes, and noise;
for audio, speed and pitch changes and background noise. Augment only the **training** split:
evaluation data must stay real.

```question
id: gd-q-stopwords
prompt: An engineer preparing documents for a RAG knowledge base removes all stop words and stems every word, as in a classic text classification pipeline. What is the main problem?
choices:
  - text: Modern embedding models and LLMs rely on natural text; stripped text embeds less accurately and reads poorly when passed to the model as context
    correct: true
  - text: Nothing; it reduces the number of tokens
    why: Fewer tokens at the cost of meaning is a bad trade for retrieval and generation.
  - text: Vector stores reject text without stop words
  - text: It makes the chunks too long
explanation: For generative AI, clean noise (boilerplate, markup, duplicates) but keep the language intact.
```

```reflect
prompt: A product team wants to switch its RAG application to a newer embedding model with better benchmarks. What steps must the migration include, and why can't they simply change the model ID in the query code?
answer: "Vectors from different models live in different spaces, so queries embedded with the new model cannot be compared with documents embedded with the old one. The migration must re-embed the whole corpus with the new model (ideally with batch inference), build a new index with the right dimensions and metric, evaluate retrieval quality on a labeled set of questions against the old index, and then switch queries and index together, keeping the old index for rollback."
```
