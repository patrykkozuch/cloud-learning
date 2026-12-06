"""Generate a new course or lab from a template that already passes validation."""

from __future__ import annotations

import textwrap
from pathlib import Path

from cloudlearn.content.models import SLUG_RE

COURSE_YAML = """\
# Course definition. Everything except `title` is optional.
title: {title}
short_title: {short_title}
description: >-
  One or two sentences about what this course covers.
icon: "📘"
color: "#6366f1"
tags: []

# Topic areas (e.g. exam domains). Weights drive practice-exam sampling and the mastery view.
domains:
  - id: fundamentals
    title: Fundamentals
    weight: 60
  - id: practice
    title: Practice
    weight: 40

# Remove this block if the course has no exam.
exam:
  title: Practice exam
  questions: 20
  time_limit_minutes: 30
  passing_score: 70

# Toolbar buttons shown in every lab of this course (a lab can override them).
lab_defaults:
  actions:
    - label: Init
      command: terraform init
    - label: Plan
      command: terraform plan
    - label: Apply
      command: terraform apply -auto-approve
    - label: Destroy
      command: terraform destroy -auto-approve
      confirm: true
"""

MODULE_YAML = """\
title: Getting started
description: What this module is about.
domain: fundamentals
objectives:
  - Describe the first important idea
  - Apply it in a small lab
"""

LESSON_MD = '''\
---
title: Welcome
minutes: 8
objectives:
  - Explain what this lesson teaches
key_points:
  - The first key point, phrased as a fact you should be able to recall
  - The second key point
pretest: [{qid}]
labs: [first-lab]
---

Write the lesson in Markdown. Keep paragraphs short and use concrete examples.

:::tip Learning tip
Callouts come in several flavours: `note`, `tip`, `warning`, `danger`, `exam`, `info`, `example`.
:::

## A diagram

```mermaid
flowchart LR
  you[You] --> app[CloudLearn] --> aws[(AWS emulator)]
```

## Check yourself

Questions inside a lesson are answered inline and then join your review queue.

```question
id: {qid}
prompt: Which of these is a question block?
choices:
  - A fenced block whose language is `question`
  - A heading
answer: A
explanation: Interactive blocks are fenced code blocks with a special language name.
```

```card
front: What happens to cards in a lesson when you finish it?
back: They are added to your spaced-repetition review queue.
```

```reflect
prompt: In your own words, why is answering questions better than rereading?
answer: Retrieving information strengthens memory more than re-exposure does (the testing effect).
```
'''

CARDS_YAML = """\
# Flashcards that are not tied to one lesson. They join your reviews when the module is finished.
- front: Front of a card (a question or cue)
  back: Back of the card (the answer)
"""

QUESTIONS_YAML = """\
# Question bank for reviews and practice exams.
# type: single (default) | multi | truefalse | text
- prompt: Which answer is correct?
  choices: [This one, Not this one, Nor this one]
  answer: A
  explanation: Explain why, so wrong answers turn into learning.

- type: truefalse
  prompt: Practice exams sample questions according to domain weights.
  answer: true
"""

LAB_YAML = """\
title: {title}
summary: Create your first resource against the local AWS emulator.
difficulty: beginner
mode: guided            # guided | faded | challenge
minutes: 15
tags: [terraform]
objectives:
  - Write a Terraform resource
  - Apply it and verify the result
open: [main.tf]
checks:
  - name: Terraform files are formatted
    run: terraform fmt -check -recursive
    hint: Run `terraform fmt` in the terminal.
  - name: Configuration is valid
    run: terraform validate -no-color
    hint: Click **Init** first, then fix the errors shown.
  - name: The bucket exists
    run: python "$LAB_DIR/checks/check_bucket.py"
    hint: Did you run `terraform apply`?
hints:
  - Look at the `aws_s3_bucket` resource in the Terraform AWS provider docs.
  - The bucket name must be `my-first-bucket`.
"""

LAB_README = """\
# {title}

Write the instructions here. Learners see this next to the editor.

1. Open `main.tf` and complete the TODO.
2. Click **Init**, then **Apply**.
3. Click **Run checks**.
"""

LAB_PROVIDER_TF = """\
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

# Credentials and the emulator endpoint come from environment variables set by the lab
# runner (AWS_ENDPOINT_URL, AWS_ACCESS_KEY_ID, ...). Path-style S3 URLs are needed
# because the emulator is not reachable through per-bucket DNS names.
provider "aws" {
  region            = "us-east-1"
  s3_use_path_style = true
}
"""

LAB_STARTER_TF = """\
# TODO: create an S3 bucket named "my-first-bucket"
"""

LAB_SOLUTION_TF = """\
resource "aws_s3_bucket" "first" {
  bucket = "my-first-bucket"
}
"""

LAB_CHECK_PY = '''\
"""Exit 0 when the lab goal is met; print a helpful message and exit 1 otherwise."""

from cloudlearn.checks import aws, expect

buckets = [b["Name"] for b in aws("s3").list_buckets().get("Buckets", [])]
expect("my-first-bucket" in buckets, f"Bucket 'my-first-bucket' not found (found: {buckets or 'none'})")
print("Bucket exists")
'''


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def create_lab(course_dir: Path, lab_id: str, title: str | None = None) -> Path:
    if not SLUG_RE.match(lab_id):
        raise ValueError("lab id must be lowercase letters, digits, '-' or '_'")
    labs = course_dir / "labs"
    existing = sorted(p for p in labs.iterdir() if p.is_dir()) if labs.exists() else []
    folder = labs / f"{len(existing) + 1:02d}-{lab_id}"
    if folder.exists():
        raise FileExistsError(folder)
    title = title or lab_id.replace("-", " ").capitalize()
    _write(folder / "lab.yaml", LAB_YAML.format(title=title))
    _write(folder / "README.md", LAB_README.format(title=title))
    _write(folder / "starter" / "providers.tf", LAB_PROVIDER_TF)
    _write(folder / "starter" / "main.tf", LAB_STARTER_TF)
    _write(folder / "solution" / "providers.tf", LAB_PROVIDER_TF)
    _write(folder / "solution" / "main.tf", LAB_SOLUTION_TF)
    _write(folder / "checks" / "check_bucket.py", LAB_CHECK_PY)
    return folder


def create_course(parent: Path, course_id: str, title: str | None = None) -> Path:
    if not SLUG_RE.match(course_id):
        raise ValueError("course id must be lowercase letters, digits, '-' or '_'")
    folder = parent / course_id
    if folder.exists():
        raise FileExistsError(folder)
    title = title or course_id.replace("-", " ").title()
    short_title = title if len(title) <= 24 else textwrap.shorten(title, 24, placeholder="…")
    _write(folder / "course.yaml", COURSE_YAML.format(title=title, short_title=short_title))
    module = folder / "knowledge" / "01-getting-started"
    _write(module / "module.yaml", MODULE_YAML)
    _write(module / "01-welcome.md", LESSON_MD.format(qid="welcome-blocks"))
    _write(module / "cards.yaml", CARDS_YAML)
    _write(module / "questions.yaml", QUESTIONS_YAML)
    create_lab(folder, "first-lab", "Your first lab")
    return folder
