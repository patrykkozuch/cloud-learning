# Writing courses

A course is a folder of plain files: YAML for structure, Markdown for lessons, and ordinary
project files for labs. The app picks up new and changed files within a couple of seconds,
so you can keep it open while you write.

```
courses/
  aws-saa/                      one course (the folder name is its id)
    course.yaml
    knowledge/
      01-iam/                   a module ("01-" only sets the order)
        module.yaml
        01-iam-essentials.md    a lesson
        cards.yaml              flashcards for the module
        questions.yaml          questions for the module
    labs/
      01-s3-cli-basics/         a lab
        lab.yaml
        README.md               instructions
        starter/                files the learner starts with
        solution/               reference solution (shown on request)
        checks/                 scripts the checks run
```

Start from a skeleton and check your work as you go:

```bash
uv run cloudlearn new-course aws-sysops --title "AWS SysOps Administrator"
uv run cloudlearn new-lab courses/aws-sysops ec2-basics --title "Launch an instance"
uv run cloudlearn validate            # every problem, with file and line
```

The app shows content errors on the Courses page instead of refusing to start, so a typo
never locks you out.

## Ids and ordering

- Folder and file names may start with a number and `-` or `_` to set the order: `01-iam`,
  `02-s3`. The rest of the name is the id (`iam`, `s3`).
- Ids use lowercase letters, digits, `-` and `_`.
- Questions and cards get an id from their text when you leave it out. Give them an explicit
  `id` if you may reword them later. Progress is stored by id, so changing it starts the item
  from scratch.

## course.yaml

```yaml
title: AWS Certified Solutions Architect – Associate
short_title: AWS SAA               # used in navigation; defaults to title
description: What the course covers (Markdown).
icon: "☁️"
color: "#d97706"                   # course accent colour
tags: [aws, certification]

domains:                           # optional topic areas, e.g. exam domains
  - id: secure
    title: Design secure architectures
    weight: 30                     # relative share of practice-exam questions
  - id: resilient
    title: Design resilient architectures
    weight: 26

exam:                              # optional: enables the timed practice exam
  title: Practice exam (SAA-C03 format)
  questions: 65
  time_limit_minutes: 130          # scaled down when the bank has fewer questions
  passing_score: 72                # percent

lab_defaults:                      # toolbar buttons for labs that do not set their own
  actions:
    - label: Init
      command: terraform init
    - label: Apply
      command: terraform apply -auto-approve
    - label: Destroy
      command: terraform destroy -auto-approve
      confirm: true                # asks before running
```

Domains drive the practice exam (questions are drawn in proportion to the weights) and the
mastery-by-domain charts. An item's domain comes from its own `domain`, else its lesson's,
else its module's.

## module.yaml

Optional. Without it the module title comes from the folder name.

```yaml
title: Identity and Access Management
description: Users, roles, policies and how AWS evaluates them.
domain: secure                     # default domain for everything in the module
objectives:
  - Choose between users, groups and roles
```

## Lessons

A lesson is a Markdown file with YAML front matter:

```markdown
---
title: IAM essentials
minutes: 15
objectives:
  - Tell IAM users, groups and roles apart
key_points:                        # shown after the free-recall step, to check yourself
  - Every request is denied by default; an explicit Deny always wins
pretest: [iam-eval-deny, iam-role-ec2]   # question ids asked before and after the lesson
labs: [iam-least-privilege]        # labs offered at the end
domain: secure
---

AWS Identity and Access Management (IAM) answers one question for every API call...

## Identities
```

How the lesson page uses these fields, and why, is in [learning-science.md](learning-science.md):

1. **Warm-up.** The `pretest` questions, answered before reading. Getting them wrong is
   expected and helps you learn the material that follows. They are asked again at the end
   to show the gain.
2. **Reading**, with interactive blocks inline (below).
3. **Free recall.** You write down everything you remember, then compare with `key_points`.
4. **Completion** adds the lesson's questions and cards to your review queue. When the last
   lesson of a module is done, the module's `questions.yaml` and `cards.yaml` join too.

Use `##` headings for sections: they make up the "On this page" outline.

### Interactive blocks

Fenced blocks with these languages become interactive. Their content is YAML.

````markdown
```question
id: iam-boundary
prompt: A permissions boundary on a role allows `s3:*`. The role's policy allows `s3:GetObject` and `ec2:*`. What can the role do?
choices:
  - text: Everything in S3 and EC2
  - text: "`s3:GetObject` only"
    why: Effective permissions are the intersection of the boundary and the identity policy.
  - text: Nothing, until the boundary allows EC2
answer: B
explanation: A boundary caps permissions; it never grants any.
```

```card
front: What does an IAM role's trust policy decide?
back: Who may assume the role (the principals).
```

```reflect
prompt: In your own words, why is attaching a role to an EC2 instance safer than storing access keys on it?
answer: Role credentials are temporary and rotated automatically; keys on disk last until someone revokes them.
```
````

- **question** — answered in place, with immediate feedback; joins the review queue later.
- **card** — a flashcard you flip and rate.
- **reflect** — a self-explanation prompt: you write your answer, then see the model answer.

### Other Markdown features

- Callouts: `:::tip`, `:::note`, `:::info`, `:::warning`, `:::danger`, `:::exam`, `:::example`,
  each closed with `:::`. Text after the name replaces the default title (`:::exam Exam tip`).
- Diagrams: fenced `mermaid` blocks. They take the app's colours and are redrawn when the
  learner switches between dark and light.
- Code blocks with syntax highlighting and a copy button (`hcl`, `terraform`, `bash`, `python`,
  `json`, `yaml`, ...).
- Tables, footnotes, task lists, definition lists, strikethrough.
- Images with relative paths, resolved from the lesson's folder: `![VPC](vpc.png)`. The app is
  dark by default, so prefer images with an opaque background. To ship one version per theme,
  add `#dark-only` or `#light-only` to the path: `![VPC](vpc-dark.png#dark-only)` and
  `![VPC](vpc.png#light-only)` show only in that theme.

## Questions (questions.yaml)

A list of questions for the module, in the same format as `question` blocks.

```yaml
- id: s3-versioning-delete
  prompt: Versioning is enabled on a bucket. What happens when you delete an object without a version id?
  choices:
    - S3 removes every version of the object
    - text: S3 adds a delete marker; earlier versions stay
      why: A simple DELETE on a versioned bucket only hides the object.
    - The request fails until you suspend versioning
  answer: B
  explanation: Delete the delete marker to bring the object back.
  domain: resilient

- id: s3-log-cost
  type: multi                      # several correct answers
  prompt: Which TWO changes lower the cost of keeping access logs for seven years?
  choices: [...]
  answer: [A, C]

- id: iam-nested-groups
  type: truefalse
  prompt: IAM groups can contain other groups.
  answer: false

- id: s3-lifecycle-name
  type: text                       # typed answer, compared ignoring case and spaces
  prompt: Which S3 feature moves objects to cheaper storage classes on a schedule?
  answers: [lifecycle rules, lifecycle configuration, lifecycle]
```

| Field | Meaning |
|---|---|
| `type` | `single` (default), `multi`, `truefalse` or `text` |
| `prompt` | The question (Markdown) |
| `choices` | Plain strings, or `{text, correct, why}` mappings. `why` explains that option after answering |
| `answer` | Letter(s) of the correct choice(s), or `true`/`false` for `truefalse`. Alternative: `correct: true` on choices |
| `answers` | Accepted answers for `text` questions |
| `explanation` | Shown after answering (Markdown) |
| `domain`, `tags` | Classification |
| `exam` | `false` keeps the question out of practice exams (text questions never appear there) |
| `shuffle` | `false` keeps the choice order, e.g. for "all of the above" |

Write exam-style questions as scenarios with plausible distractors, and use `why` to explain
the wrong options: that feedback is where much of the learning happens.

## Flashcards (cards.yaml)

```yaml
- front: What is the default effect of an IAM request with no matching Allow?
  back: An implicit deny.
- id: s3-one-zone
  front: Which S3 storage class keeps data in a single Availability Zone?
  back: S3 One Zone-IA.
  domain: cost
```

Keep cards atomic: one fact per card. Prefer questions for anything that needs reasoning.

## Labs

A lab is a small project the learner works on in the browser IDE: an editor with
IntelliSense (Terraform and Python), a terminal, toolbar actions and automatic checks, all
against the local AWS emulator.

### lab.yaml

```yaml
title: Least-privilege role for a Lambda function
summary: One sentence for the lab list.
difficulty: intermediate           # beginner | intermediate | advanced (sets the XP)
mode: faded                        # guided | faded | challenge (see below)
minutes: 25
domain: secure
modules: [iam]                     # modules this lab practises
tags: [terraform, iam]
objectives:
  - Write a trust policy that only Lambda can use
open: [main.tf]                    # files opened at start (must exist in starter/)
actions:                           # toolbar buttons; default: the course's lab_defaults
  - label: Validate
    command: terraform validate
checks:
  - name: Configuration is valid
    run: terraform validate -no-color
  - name: Only Lambda can assume report-reader
    run: python "$LAB_DIR/checks/check.py" trust
    hint: The trust policy's principal should be `lambda.amazonaws.com`.   # shown when it fails
    timeout: 120                   # seconds; default CLOUDLEARN_CHECK_TIMEOUT
hints:                             # revealed one at a time, on request
  - Start from the `aws_iam_policy_document` data source.
  - "`s3:ListBucket` applies to the bucket ARN, `s3:GetObject` to `arn:...:bucket/*`."
```

**Modes** follow the worked-example research: a *guided* lab is a worked example with a few
gaps, a *faded* lab leaves more out, and a *challenge* gives requirements only. Order labs from
guided to challenge within a topic.

### Files

- `starter/` is copied into the learner's workspace when the lab starts (and on "Reset lab
  files"). Put TODO comments where the learner should work.
- `solution/` is the reference solution. The learner can view it, file by file, with a diff
  against their own files. Hints and the solution both give up the +25 XP "no help" bonus,
  so the app asks before the first hint and before showing the solution.
- `checks/` holds scripts the checks run. Learners cannot see it in their workspace.
- `README.md` holds the instructions, shown next to the editor.

### Checks

A check is a shell command run in the workspace. Exit status 0 means it passed; its output
is shown to the learner either way, so print a helpful message. Checks run with:

- the workspace as the working directory, also in `$WORKSPACE`;
- `$LAB_DIR`, the lab folder in the course, so `python "$LAB_DIR/checks/check.py"` works;
- `AWS_ENDPOINT_URL`, credentials and region pointing at the emulator;
- Python with `boto3` and the `cloudlearn.checks` helpers.

```python
"""The bucket named by the `bucket_name` output exists and carries the ManagedBy tag."""
from cloudlearn.checks import aws, expect, fail, terraform_output

name = terraform_output("bucket_name")
s3 = aws("s3")
names = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
expect(name in names, f"Bucket {name!r} not found. Did you run Apply?")
```

| Helper | What it does |
|---|---|
| `expect(condition, message)` | Fail with `message` unless `condition` is true |
| `fail(message)` | Fail with `message` |
| `aws(service)` | A boto3 client for the emulator |
| `terraform_output(name)`, `terraform_outputs()` | Outputs from the workspace's state |
| `terraform_state()`, `terraform_resources(type)` | `terraform show -json`, and the resources in it (including modules) |
| `read_file(path)`, `workspace()` | Files in the workspace |

Good checks test the *outcome* (the bucket exists and is versioned) rather than the exact
code, so different correct solutions pass. Several small checks with specific messages teach
more than one big one.

### Testing a lab

Before publishing a lab, run its solution through the checks: open the lab, use "Show
solution" → "Copy to workspace" for each file, apply, and run the checks. Then reset the lab
and make sure the starter files fail the checks with helpful messages.

## Emulator coverage

Labs run against an AWS emulator, not AWS. [Floci](https://github.com/floci-io/floci) (the
default) covers the common services well, but not every API or edge case. Keep labs to
well-supported services (S3, IAM, STS, DynamoDB, SQS, SNS, Lambda, CloudWatch, ...), and test
each lab against the emulator you ship with. Services that run containers (Lambda, EC2, RDS,
ECS) need the Docker socket mounted into the emulator; see `compose.yaml`.
