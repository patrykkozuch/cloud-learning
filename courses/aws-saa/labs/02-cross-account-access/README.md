# Cross-account access for an auditor

An external audit firm, AWS account **111122223333**, must read the quarterly reports in the
bucket `saa-audit-reports` — and nothing else. The firm audits many companies from the same
account, so it gave you an **external ID**, `audit-7731`, to put in your trust policy.

You will create the role `saa-audit-reader`:

```mermaid
flowchart LR
  auditor["Auditor's account<br/>111122223333"] -- "sts:AssumeRole<br/>+ ExternalId audit-7731" --> role["Role saa-audit-reader<br/>(your account)"]
  role -- "s3:ListBucket, s3:GetObject" --> bucket[(saa-audit-reports)]
```

1. **Trust policy** (`trust-policy.json`): the principal is filled in. Add a **condition** that
   requires the external ID.
2. **Session length** (`steps.sh`, step 2): sessions should last at most one hour.
3. **Permission policy** (`read-reports.json`): listing the bucket is allowed. Add a statement
   that lets the role read the objects in it.
4. **Play the auditor** (`steps.sh`, step 4): pass the external ID when you assume the role.
5. Click **Run steps.sh**, read the output, then **Run checks**.

:::note About the emulator
On real AWS only the auditor's account could assume this role, and only with the right external
ID. The local emulator does not enforce trust policies, which lets you play the auditor from
your own account and see the temporary credentials STS hands out. The checks read the policies
back to make sure they would hold on AWS.
:::

**Explore:**

- Open `session.json`. Which three values make up temporary credentials, and when do they expire?
- `whoami.json` shows an ARN of the form `arn:aws:sts::…:assumed-role/<role>/<session>`. Where
  did the session name come from?
- Try `aws sts assume-role … --duration-seconds 7200`. Why does it fail?
