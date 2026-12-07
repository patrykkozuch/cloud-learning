---
title: Evaluating generative AI, RAG and agents
minutes: 30
objectives:
  - Build an evaluation dataset for a generative AI application
  - Compute and interpret reference-based metrics such as exact match, token F1, ROUGE, BLEU and BERTScore
  - Use LLM-as-a-judge and human evaluation, and control judge bias
  - Run Amazon Bedrock model, RAG and agent evaluations and use them as release gates
key_points:
  - "Generative outputs have many acceptable answers, so evaluate several dimensions: correctness, faithfulness, completeness, helpfulness, safety, style, latency and cost"
  - "ROUGE (overlap with references, recall-oriented) suits summaries; BLEU (n-gram precision with a brevity penalty) suits translation; BERTScore and embedding similarity reward paraphrases"
  - "LLM-as-a-judge scales rubric-based scoring; check it against human ratings and control position, verbosity and self-preference bias"
  - "Bedrock evaluations: programmatic (accuracy, robustness, toxicity), judge-based (11 built-in metrics plus custom), human (own or AWS-managed reviewers), RAG retrieval-only and retrieve-and-generate"
  - "AgentCore Evaluations scores agents' task completion and tool use, on demand (CI/CD) or online on sampled live traces"
pretest: [ev-rouge, ev-llm-judge]
labs: [genai-evaluation]
---

Classic models have a label and a metric. Generative models produce text that can be correct in
a hundred different wordings, wrong in subtle ways, or right but unsafe. Evaluation has to cover
several dimensions, and it has to be automated enough to run on every change.

## The evaluation dataset comes first

- **Representative prompts** sampled from real (or realistic) traffic, across topics, lengths and
  languages.
- **Reference answers** where a correct answer exists; rubrics where it doesn't.
- **Edge and adversarial cases:** out-of-scope questions, missing information, prompt injection
  attempts, harmful requests.
- **For RAG:** the question, the relevant documents or chunks, and the expected answer.
- **Versioned and fixed**, so scores are comparable across prompt and model versions.

## Reference-based metrics

| Metric | Compares | Good for | Blind spot |
|---|---|---|---|
| Exact match | Whole answer equals reference | Short factual answers, labels | Any rewording fails |
| Token F1 | Overlapping words, precision and recall | Extractive question answering | Synonyms |
| **ROUGE-1 / ROUGE-2** | Unigram / bigram overlap, recall-oriented | Summaries | Paraphrases, factual errors with the right words |
| **ROUGE-L** | Longest common subsequence | Summaries, sentence order | Same |
| **BLEU** | N-gram precision (1-4) with a brevity penalty | Translation | Recall; single references |
| METEOR | Matches with stems and synonyms | Translation | |
| **BERTScore** / embedding similarity | Similarity of contextual embeddings | Paraphrased answers | Can score fluent wrong answers highly |

A worked example: reference "the cat sat on the mat", candidate "the cat lay on the mat". Five of
six unigrams match, so ROUGE-1 recall and precision are both 5/6 ≈ 0.83, while exact match is 0.

```question
id: ev-q-rouge-limits
prompt: An assistant's answer "Refunds are issued within five business days" is correct, but the reference says "You'll get your money back in 5 working days". ROUGE-L is low. What does this show?
choices:
  - text: Overlap metrics penalize correct paraphrases; add a semantic metric (BERTScore) or an LLM judge for correctness
    correct: true
  - text: The answer is wrong
  - text: ROUGE-L should be replaced by BLEU
    why: BLEU is also an overlap metric with the same weakness.
  - text: The reference answer must be deleted
explanation: Lexical metrics are cheap and useful for regressions, but correctness of free text needs semantic comparison or judgment.
```

## LLM-as-a-judge

A judge model scores each response against a **rubric**: for example correctness 1-5 with
definitions per level, given the question, the response and (if available) a reference or the
retrieved context. It scales to thousands of responses, but it is a model too:

| Bias | Effect | Mitigation |
|---|---|---|
| Position bias | Prefers the first (or second) answer in pairwise comparisons | Score both orders and combine |
| Verbosity bias | Prefers longer answers | Rubric that rewards concision; length-controlled comparisons |
| Self-preference | Prefers outputs from its own model family | Use a judge from another family; compare several judges |
| Leniency or inconsistency | Scores drift between runs | Temperature 0, explicit rubrics, examples of each score |

**Validate the judge:** have humans rate a sample, measure agreement with the judge, and fix
the rubric until they agree.

## Human evaluation

Humans remain the reference for subjective qualities (brand voice, helpfulness, empathy) and
high-stakes domains. Keep it efficient: clear rubrics, several raters per item, a gold set to
check raters, and use humans to **calibrate** automated metrics rather than to score everything.

## Amazon Bedrock evaluations

| Evaluation | What it does | Metrics |
|---|---|---|
| Programmatic (automatic) model evaluation | Scores a model on built-in or your own datasets for a task type (text generation, summarization, question answering, classification) | Accuracy (for example BERTScore or F1, depending on the task), robustness (changes under perturbed inputs), toxicity |
| Judge-based model evaluation | An evaluator model scores responses | 11 built-in metrics: correctness, completeness, faithfulness, helpfulness, logical coherence, relevance, following instructions, professional style and tone, harmfulness, stereotyping, refusal; plus **custom metrics** with your own judge prompt |
| Human-based evaluation | Your own reviewers (or an AWS-managed team) rate responses | Built-in or custom metrics such as brand voice |
| RAG evaluation: retrieval only | Scores a knowledge base's (or your own RAG system's) retrieved context | Context relevance, context coverage |
| RAG evaluation: retrieve and generate | Scores the end-to-end answer | Correctness, completeness, faithfulness and more, including citation quality |

You can **bring your own inference responses**, which lets Bedrock evaluate any model or RAG
system, including ones hosted outside Bedrock, and a compare view puts several evaluation jobs
side by side. Outside Bedrock, the open-source **fmeval** library runs similar evaluations, for
example for models on SageMaker AI endpoints.

## Evaluating agents

Agents add new failure modes: the wrong tool, wrong arguments, loops, and tasks abandoned
halfway. **Amazon Bedrock AgentCore Evaluations** (generally available since March 2026) scores
agent sessions with built-in evaluators for response quality, safety, task completion and tool
usage, plus custom evaluators (an LLM prompt, or code in Lambda) and ground truth such as
expected tool sequences. It runs **on demand** (development and CI/CD regression tests) or
**online**, sampling and scoring live traces, with results in AgentCore Observability.

## Evaluation as a release gate

```mermaid
flowchart LR
  C[Change: prompt, model,<br/>retrieval or agent] --> E[Run evaluation set:<br/>metrics + judge]
  E --> G{Scores ≥ current<br/>version minus tolerance?<br/>Safety checks pass?}
  G -- yes --> D[Deploy]
  G -- no --> X[Block and report]
  D --> O[Online evaluation<br/>on sampled traffic]
  O --> C
```

```question
id: ev-q-eval-gate
prompt: A team updates its prompt template weekly. Last month an update silently lowered answer correctness. What prevents this from reaching users again?
choices:
  - text: Run the fixed evaluation set (with judge metrics and safety checks) automatically in the deployment pipeline, and block a prompt version whose scores fall below the current version by more than a set tolerance
    correct: true
  - text: Ask the prompt author to test a few questions manually
    why: A few hand-picked questions miss regressions.
  - text: Monitor CloudWatch latency
    why: Latency says nothing about correctness.
  - text: Increase the model's temperature
explanation: "Prompts and models are code: version them, test them against a golden set, and gate releases on the results."
```

```card
id: ev-c-bedrock-eval-types
front: Which evaluation types does Amazon Bedrock offer?
back: Programmatic model evaluation (accuracy, robustness, toxicity), judge-based model evaluation (built-in and custom metrics), human evaluation, and RAG evaluation (retrieval only, or retrieve and generate).
```

```card
id: ev-c-judge-biases
front: Which biases affect LLM judges, and how do you reduce them?
back: Position, verbosity and self-preference bias, plus inconsistency. Swap answer order, use clear rubrics and temperature 0, use a judge from another model family, and validate against human ratings.
```

:::note
The emulator's Bedrock runtime returns stub text, so the **genai-evaluation** lab works on
saved responses from two prompt versions: you implement ROUGE, BLEU and token F1, compare the
versions and write a release gate, exactly what you'd run on real outputs.
:::

```reflect
prompt: Design the evaluation for a RAG assistant that answers HR policy questions. Which datasets, metrics and gates would you use before release and after?
answer: "Dataset: 300 real questions with the relevant policy chunks and reference answers, plus out-of-scope, missing-information and injection cases. Before release: retrieval-only evaluation (context relevance and coverage, recall@k on labeled chunks), retrieve-and-generate evaluation with judge metrics (correctness, completeness, faithfulness, refusal for out-of-scope), a human review of a sample to validate the judge, and a gate comparing scores with the current version. After release: online sampling with judge metrics and user feedback, tracked per prompt and model version."
```
