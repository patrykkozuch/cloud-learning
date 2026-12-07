# Evaluate prompt versions and gate the release

The ACME router assistant runs prompt **v1**. The team wrote **v2**, a more detailed prompt,
and after review **v3**. Before a prompt reaches customers, the deployment pipeline runs it
against a **golden set**: 16 questions with reference answers and the facts each answer must
contain. The model's outputs for each version are saved in `outputs/`. Your job is the scoring
and the gate.

```mermaid
flowchart LR
  G[golden_set.jsonl<br/>references + required facts] --> S[score<br/>token F1, ROUGE-L, BLEU]
  O[outputs/v1, v2, v3] --> S
  S --> GT{gate<br/>drop > 0.02?<br/>missing facts?}
  GT -- no --> P[promote<br/>exit 0]
  GT -- yes --> B[block<br/>exit 1, build fails]
  S --> R[(S3 report)]
```

Complete the **TODOs** in `evaluate_prompts.py`:

1. **`token_f1`** - harmonic mean of token precision and recall.
2. **`lcs_length`** - the longest common subsequence, which ROUGE-L is built on.
3. **`brevity_penalty`** - BLEU is a precision metric, so without this penalty a two-word answer
   made of correct words scores perfectly.
4. **`gate`** - block when a metric drops more than the tolerance, or when any answer misses a
   required fact.
5. **`main`** - exit with status 1 when the gate blocks, so the CI build fails.

Click **Evaluate v2**. Every average improves on v1, and yet the gate blocks it: v2 says the
warranty is one year instead of two. One wrong fact in sixteen barely moves an average, but it's
the answer that creates a complaint. Then click **Evaluate v3**.

:::note What the emulator does and doesn't do
The emulator's Bedrock returns a fixed stub response, so the lab scores saved outputs instead
of calling a model. With real Bedrock you would generate each version's outputs with the
prompt from Prompt Management (or run a Bedrock evaluation job with a judge model) and keep this
gate in CodeBuild or a pipeline step. Overlap metrics like these reward wording, not meaning:
pair them with an LLM-as-a-judge or BERTScore for paraphrases, and with human review of samples.
:::

:::tip Exam angle
ROUGE suits summaries (recall of reference content), BLEU translation (n-gram precision with a
brevity penalty), exact match and token F1 extractive answers, BERTScore paraphrases. Treat
prompts like code: version them, test them on a golden set and gate the release.
:::

**Explore:** run `python evaluate_prompts.py --candidate v1 --baseline v3` to see the gate block
a version on metric drops alone.
