# Challenge: lock down a training dataset

The fraud team has received a year of labeled card transactions to train a new detection model,
and a contractor team of data scientists will run the training jobs. Before anyone touches the
data, security sets six requirements. There's no starter code: write `main.tf` from the
requirements, using the names below, which the checks look for.

```mermaid
flowchart LR
  DS[fraud-data-scientist<br/>role] -->|CreateTrainingJob only if isolated,<br/>in ml-private, encrypted| JOB[Training job]
  DS -->|iam:PassRole, only to SageMaker AI| TR[fraud-training<br/>execution role]
  JOB --> TR
  TR -->|read training/, write models/| B[(fraud-training-data<br/>SSE-KMS, private, versioned)]
  TR -->|Decrypt, GenerateDataKey| K[alias/fraud-training-data<br/>rotating key]
  subgraph VPC[ml-private VPC, no internet gateway]
    SUB[2 private subnets] --> EP[S3 gateway endpoint<br/>only fraud-training-data]
  end
  JOB -.runs in.- SUB
  EP --> B
```

**Requirements**

1. **Key**: a customer managed KMS key with automatic rotation, with the alias
   `alias/fraud-training-data`.
2. **Bucket** `fraud-training-data`: default encryption with that key (SSE-KMS) and an S3
   Bucket Key, all four Block Public Access settings on, and versioning enabled.
3. **Bucket policy**: deny every request to the bucket and its objects that doesn't use TLS, and
   deny uploads that ask for an encryption other than SSE-KMS. Reads over TLS, and uploads that
   use SSE-KMS with your key, still work.
4. **Training role** `fraud-training`: only SageMaker AI can assume it. It can read objects under
   `training/`, list only that prefix, write objects under `models/`, decrypt and generate data
   keys with your key, and write logs to the `/aws/sagemaker/TrainingJobs` log group. Nothing else.
5. **Network**: a VPC tagged `Name = ml-private` with two private subnets in two Availability
   Zones and no internet gateway, and an S3 gateway endpoint on the subnets' route table whose
   policy reaches only `fraud-training-data`.
6. **Data scientist role** `fraud-data-scientist`, which principals in the account can assume: it
   can create training jobs only with network isolation on, in the `ml-private` subnets, and with
   the storage volume encrypted by your key. It can pass only `fraud-training`, and only to
   SageMaker AI.

The checks ask the **IAM policy simulator** what your policies allow, so any correct way of
writing them passes. **Test the training role** and **Test a job without isolation** run the
simulator for you; change the actions, resources and context keys to explore.

:::note What the emulator does and doesn't do
The emulator stores the key, bucket, roles, VPC and endpoint, and its policy simulator evaluates
conditions, but it doesn't enforce IAM, bucket or endpoint policies on real requests: an upload
without TLS or with AES256 still succeeds here. Bucket and endpoint policies are checked by
simulating them as identity policies. In AWS, a training job in a VPC also needs EC2 network
interface permissions (such as `ec2:CreateNetworkInterface`) on its execution role, and if
anything in the VPC pulls container images from Amazon ECR, the endpoint policy must also allow
the S3 bucket where ECR stores image layers.
:::

:::tip Exam angle
Explicit denies in bucket policies enforce TLS (`aws:SecureTransport`) and encryption headers,
and an explicit deny always wins. Using a KMS-encrypted object needs both S3 and KMS
permissions. SageMaker AI condition keys (`sagemaker:NetworkIsolation`, `sagemaker:VpcSubnets`,
`sagemaker:VolumeKmsKey` and others) turn standards into preventive controls, and `iam:PassRole`
with `iam:PassedToService` stops people from borrowing powerful roles. Gateway endpoint policies
limit what a VPC can reach; bucket policies with `aws:SourceVpce` limit where a bucket can be
reached from.
:::

**Explore:** add a statement to the bucket policy that denies requests that don't come through
your endpoint (`aws:SourceVpce`), and think about who it would lock out, such as engineers in the
S3 console. Then make a training job's volume key optional in the data scientist policy and use
the simulator to see which request slips through.
