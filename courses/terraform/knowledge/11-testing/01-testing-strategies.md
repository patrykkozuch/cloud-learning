---
title: Testing strategies
minutes: 20
objectives:
  - Explain why infrastructure code is tested against real environments
  - Keep test environments isolated, namespaced and cleaned up
  - Place static analysis, plan tests, unit, integration and end-to-end tests on the test pyramid
key_points:
  - "There is no localhost for a cloud: real tests deploy real infrastructure into an isolated sandbox account, then destroy it"
  - Give every test run unique names and its own state so tests can run in parallel, and clean up — with nuke tools as a safety net
  - "Static analysis (`validate`, `fmt -check`, tflint, Checkov or Trivy) is fast and free but only sees code"
  - "Plan tests check what Terraform intends to do without creating anything"
  - "Unit tests deploy one module, integration tests several together, end-to-end tests a whole environment — slower and more expensive the higher you go"
pretest: [tf-test-pyramid, tf-test-isolation]
---

Infrastructure code is code, and code without tests breaks. But testing it is different from
testing an application: you cannot run AWS on your laptop. Emulators — like the one behind this
course's labs — cover many services well enough for learning and quick feedback, but sooner or
later the only way to know that your load balancer, IAM policies and DNS really work is to
**deploy them** and check.

## Manual testing first

Even automated tests start as manual ones. The loop is familiar: `terraform apply` the module into a
sandbox, poke at it (`curl` the load balancer, log in to the database), fix, apply again, and
`terraform destroy` when you are done.

Two rules make this safe:

- **Isolated sandboxes.** Test in dedicated AWS accounts — ideally one per developer, and others
  for automated tests — never in staging or production. A mistake in a sandbox hurts nobody.
- **Clean up.** Forgotten test resources cost money and clutter accounts. Destroy after every
  test, and run a tool such as `cloud-nuke` or `aws-nuke` on a schedule to wipe sandbox accounts
  completely, catching whatever slipped through.

## Automated tests

Automated tests follow the same steps — deploy, validate, undeploy — in code. Because they run
in parallel and often, two more rules apply:

- **Namespace everything.** Two test runs that both create a bucket called `test-bucket` collide.
  Give names a random suffix (`random_pet`, `random_id`) and keep a separate state per run.
- **Clean up even on failure.** Test frameworks destroy at the end of a run; check that they do,
  and keep the nuke tools as a backstop.

## The test pyramid

Different kinds of tests trade speed and cost against how much they prove:

```mermaid
flowchart TB
  e2e["End-to-end tests<br/>whole environment · hours · rare"]
  int["Integration tests<br/>several modules together · tens of minutes"]
  unit["Unit tests<br/>one module, deployed · minutes"]
  plan["Plan tests<br/>no resources created · seconds to minutes"]
  static["Static analysis<br/>code only · seconds"]
  e2e --- int --- unit --- plan --- static
```

| Kind | What it does | Catches | Tools |
|---|---|---|---|
| Static analysis | Reads the code without running it | Syntax, type and reference errors; style; insecure settings such as public buckets | `terraform validate`, `terraform fmt -check`, tflint, Checkov, Trivy |
| Plan tests | Runs `plan` and checks the result | Wrong counts, names, tags, conditions — anything known before apply | `terraform test` with `command = plan`, `terraform show -json` with OPA/Conftest, Sentinel |
| Unit tests | Deploys one module (usually an example) and checks that it works | Real API behaviour, IAM, networking, user data | `terraform test`, Terratest |
| Integration tests | Deploys several modules together | Whether modules fit and talk to each other | `terraform test`, Terratest |
| End-to-end tests | Exercises the whole system, usually a long-lived test environment | Everything, including deployment and the application | Test suites run against staging |

The base of the pyramid is cheap, so run it on every commit — in seconds, a linter and a security
scanner catch a surprising number of mistakes. Fewer, slower tests sit on top. Unit tests in
infrastructure are bigger than in application code: there is no way to test a module without
deploying it, so a "unit" is one module rather than one function.

```question
id: tf-test-static-limits
prompt: "`terraform validate`, tflint and a security scanner all pass. What can these tools NOT tell you?"
choices:
  - text: Whether the deployed load balancer actually serves traffic, and the IAM policies really allow what the app needs
    correct: true
  - text: Whether a variable is referenced but not declared
    why: validate catches that.
  - text: Whether a bucket is configured to be public
    why: Security scanners look for exactly this.
  - text: Whether the code is formatted
    why: "`terraform fmt -check` checks formatting."
explanation: Static analysis only sees code. Behaviour needs plan tests or real deployments.
```

```card
id: c-test-rules
front: What are the rules for automated infrastructure tests?
back: Run them in isolated sandbox accounts, give every resource a unique name and every run its own state, always clean up, and use nuke tools on a schedule as a safety net.
```

```reflect
id: r-test-strategy
prompt: Your team has no tests for its Terraform modules. What would you add first, second and third, and why in that order?
answer: "First, static analysis in CI on every pull request — fmt -check, validate, tflint and a security scanner — because it is free, fast and catches common mistakes. Second, plan tests with terraform test and mocks for module logic such as counts, names and conditions, still without cloud costs. Third, a unit test per important module that deploys its example into a sandbox account and checks real behaviour, run on merges or nightly, with cleanup and unique names."
```
