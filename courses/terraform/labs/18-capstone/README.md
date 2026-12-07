# Capstone: ship an event pipeline to staging and production

The orders team needs an event pipeline. Services publish events to a topic, and a worker reads
them from a queue. Messages that keep failing move to a dead-letter queue (DLQ), where someone
can inspect them. The team wants it in staging and in production, built the way this course
taught: a tested, reusable module, remote state, guard rails, and no surprises in the plan.

```mermaid
flowchart LR
  topic["SNS topic<br/>orders-ENV"] -->|"raw delivery"| queue["SQS queue<br/>orders-ENV"]
  queue -->|"after max receives"| dlq["SQS queue<br/>orders-ENV-dlq"]
  release(["terraform_data<br/>announce"]) -.->|"release X.Y.Z"| topic
```

This is a challenge: there are no TODOs. Work through the requirements in any order, and use
**Run checks** as your acceptance tests. The lessons and earlier labs have everything you need.

## Requirements

**State.** Click **Bootstrap state bucket** once: it creates the bucket `capstone-tf-state`. Keep
this configuration's state in that bucket, encrypted, with S3-native locking (a lock file).

**The module**, in `modules/events`. Inputs: `name`, `environment` and `release`. For one
environment it creates:

- an SNS topic and an SQS queue, both named `<name>-<environment>`, and a DLQ named
  `<name>-<environment>-dlq`;
- a subscription of the queue to the topic, with raw message delivery;
- a queue policy that lets only that topic send messages to the queue;
- a redrive policy that moves a message to the DLQ after 5 failed receives.

The queue keeps messages for **7 days in prod** and **1 day in staging**; the DLQ keeps them for
14 days in both. Every topic and queue is tagged `project = capstone` and
`environment = <environment>`.

**Guard rails.** The module accepts only the environments `staging` and `prod`, and names of 3 to
21 lowercase letters, digits and hyphens that start with a letter.

**The root configuration** has the variables `name` (default `orders`), `environments` (default
`["staging", "prod"]`) and `release`. It calls the module as `module "events"`, once per
environment, and outputs `topic_arns` and `queue_urls` (maps from environment to value) and
`release`.

**Release announcements.** Whenever the release changes, the configuration publishes the message
`release <version>` to every environment's topic, so the workers hear about it. No resource
publishes a message, so use an escape hatch: `terraform_data` with a `local-exec` provisioner
that runs `aws sns publish`. Announce each release once, not on every apply, and make sure the
queue is subscribed before the message goes out. Deploy release `1.0.0` first (it's in
`terraform.tfvars`), then release `2.0.0`.

**Tests.** `tests/events.tftest.hcl` tests the module with a mocked AWS provider: at least three
run blocks, one of which proves that a bad environment is rejected.

## Watch out for

- Provisioners run even in tests with a mocked provider. Keep test runs to plans
  (`command = plan`). When an assertion needs a value that is unknown until apply, such as an ARN,
  give it a value during the plan with `override_resource` and `override_during = plan`.
- A run block tests a module directly with `module { source = "./modules/events" }`; addresses in
  its assertions are then relative to that module.
- When you're done, a plan must show no changes.

**Explore:**

- Deploy release `2.0.1` and read the plan: which resource is replaced, and why only that one?
- Add `qa` to `environments` with `-var`: where does the plan stop, and whose error message do
  you see?
- `aws sqs receive-message --queue-url "$(terraform output -json queue_urls | jq -r .prod)"`
  shows an announcement as a worker would see it.
