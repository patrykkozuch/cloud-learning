---
title: Deploying agents
minutes: 25
objectives:
  - Explain the agent loop and the infrastructure each step needs
  - Map agent requirements to AgentCore services
  - Deploy an agent to AgentCore Runtime and invoke it with session IDs
  - Bound agents with limits, permissions, policies and guardrails
key_points:
  - "An agent is a model in a loop: it chooses a tool, observes the result and repeats until it can answer, so it needs compute, tools, memory, identity and limits"
  - "AgentCore Runtime hosts agents from any framework (Strands Agents, LangGraph, CrewAI and others) and any model, with one isolated microVM per session"
  - "Gateway turns APIs, Lambda functions and MCP servers into MCP tools; Identity handles OAuth on behalf of users; Memory keeps short-term and long-term state"
  - "Bedrock Agents Classic stopped accepting new customers on 30 July 2026; new agents use AgentCore, either with a framework or with the managed harness"
  - "Bound every agent with iteration and time limits, least-privilege tool access, Cedar policies at the gateway, guardrails and tracing"
pretest: [dp-agentcore-runtime, dp-agentcore-gateway]
---

A single model call answers one prompt. An **agent** pursues a goal: the model decides which
tool to call, reads the result, and decides again, until it can answer or hits a limit.

```mermaid
flowchart LR
  U[User goal] --> M[Model chooses<br/>next step]
  M -- tool call --> T[Tool<br/>API, Lambda, code, browser]
  T -- result --> M
  M -- final answer --> R[Response]
  M -. reads and writes .-> MEM[(Memory)]
```

Every arrow needs infrastructure: compute that can run for minutes or hours, tool endpoints
with credentials, memory across turns and sessions, identity to act for a user, traces to debug
failures, and limits so a confused agent can't loop forever.

## Where agents run

| Option | You provide | Notes |
|---|---|---|
| **AgentCore Runtime** | Agent code in any framework, as a container image in ECR or a Python or Node.js code package in S3 | One microVM per session; up to 8 hours per session on microVMs, longer on dedicated instance capacity; HTTP, MCP, A2A and AG-UI protocols; public or VPC network mode |
| **AgentCore harness** (GA June 2026) | Configuration only: model, instructions, tools, skills, limits | AgentCore runs the loop; export to Strands Agents code when you need custom orchestration |
| **Bedrock Agents Classic** | An agent definition: instructions, action groups, knowledge bases | Maintenance: closed to new customers since 30 July 2026, existing users keep access |
| **AWS Lambda** | A short agent or a single tool | 15-minute limit, no built-in session isolation |
| **Amazon ECS or EKS** | Containers you operate | Full control, but you build session handling, scaling and security yourself |

## AgentCore building blocks

The services can be used together or one at a time, with agents hosted anywhere.

| Service | What it does | Exam cue |
|---|---|---|
| **Runtime** | Hosts the agent, one isolated microVM per session | "Any framework", "isolated sessions", "runs for hours" |
| **Memory** | Short-term memory of events within a session; long-term records (facts, preferences, summaries) extracted across sessions | "Remember the user next week" |
| **Gateway** | Turns OpenAPI and Smithy APIs, Lambda functions and existing MCP servers into MCP tools behind one endpoint, with IAM or OAuth | "Expose existing APIs as agent tools" |
| **Identity** | Authenticates callers and manages outbound OAuth tokens and API keys in a vault, so the agent acts for a user | "On behalf of the user" |
| **Code Interpreter** and **Browser** | Sandboxed code execution and an isolated cloud browser | "Run generated code safely", "use a website" |
| **Policy** | Cedar rules, which can be written in natural language, that Gateway checks before every tool call | "Deterministic limits on what tools can do" |
| **Observability** | Traces, spans and metrics in CloudWatch through OpenTelemetry | "Find why tool calls fail" |
| **Evaluations** | Built-in and custom evaluators, online on sampled traffic or on demand | "Measure agent quality in production" |

Agents can also call each other: a **supervisor** agent can treat specialist agents as tools, or
agents on different hosts can talk over the **Agent2Agent (A2A)** protocol. **MCP** (Model
Context Protocol) is the standard for agent-to-tool calls.

## Deploying to AgentCore Runtime

1. Wrap the agent in an entry point that implements the protocol contract. For HTTP, that is
   `POST /invocations` and `GET /ping`. The AgentCore Python SDK's app wrapper provides both.
2. Package it: build a container image and push it to ECR, or upload a code package to S3.
3. Create the runtime with an execution role that allows only the models, memory, gateway and
   logs the agent needs.
4. Invoke it with a session ID per conversation. Each update creates a new version, and named
   **endpoints** point at versions, so you can test a version before moving production traffic.

```python
import json
import uuid

import boto3

control = boto3.client("bedrock-agentcore-control")
created = control.create_agent_runtime(
    agentRuntimeName="support_agent",
    agentRuntimeArtifact={"containerConfiguration": {"containerUri": image_uri}},
    roleArn=agent_role_arn,
    networkConfiguration={
        "networkMode": "VPC",
        "networkModeConfig": {"subnets": private_subnet_ids, "securityGroups": [agent_sg_id]},
    },
    protocolConfiguration={"serverProtocol": "HTTP"},
    lifecycleConfiguration={"idleRuntimeSessionTimeout": 900, "maxLifetime": 28800},
)

agentcore = boto3.client("bedrock-agentcore")
session_id = str(uuid.uuid4())  # one ID per conversation; at least 33 characters
response = agentcore.invoke_agent_runtime(
    agentRuntimeArn=created["agentRuntimeArn"],
    runtimeSessionId=session_id,
    payload=json.dumps({"prompt": "Where is order 1234?"}),
)
```

Without an authorizer configuration, callers authenticate with IAM (SigV4). A JWT authorizer
lets end users sign in through an OAuth provider such as Amazon Cognito instead.

```question
id: dp-q-session-id
prompt: An agent on AgentCore Runtime sometimes answers one customer with details from another customer's conversation. The web backend sends the same runtimeSessionId with every request. What should the team change?
choices:
  - text: Generate a unique session ID for each conversation and reuse it only within that conversation
    correct: true
  - text: Increase the idle session timeout
    why: A longer timeout keeps the shared session alive even longer.
  - text: Create a separate agent runtime for every customer
    why: That multiplies deployments; session IDs already isolate conversations.
  - text: Move the agent to the Flex service tier
explanation: Runtime isolates each session ID in its own microVM, so sharing one ID across users shares their context.
```

## Keeping agents bounded

An agent turns model mistakes into actions, so put limits outside the model:

- **Loop limits**: a maximum number of iterations, a timeout and a token budget per request.
- **Least privilege**: an execution role and tool credentials scoped to what the agent needs;
  outbound OAuth through Identity instead of shared admin tokens.
- **Policy**: Cedar rules at the gateway, such as "forbid refunds above 500", enforced
  whatever the model decides.
- **Guardrails** on user input, tool output and responses. Text returned by tools can carry
  **indirect prompt injection**, so treat it as untrusted.
- **Human approval** before irreversible actions.
- **Tracing and alarms** on tool-call errors, latency and token use (module 13).

```question
id: dp-q-runaway-agent
prompt: An order-support agent sometimes calls the same failing inventory tool dozens of times in one request, which drives up token costs. Which TWO changes address this most directly?
type: multi
choices:
  - text: Set a maximum number of iterations and a timeout for each request
    correct: true
  - text: Trace tool calls and alarm on the tool's error rate, returning clear error messages to the model
    correct: true
  - text: Increase maxTokens so the agent can finish
    why: A bigger budget lets the loop run longer.
  - text: Switch the model to the Priority service tier
    why: Faster responses make the loop cheaper per step, not shorter.
  - text: Remove the system prompt
explanation: Hard limits stop runaway loops whatever the model does, and observability with clear tool errors finds and fixes the cause.
```

```card
id: dp-c-agentcore-services
front: Name the AgentCore services and what each does.
back: Runtime (host agents, microVM per session), Memory (short and long term), Gateway (APIs, Lambda and MCP servers as MCP tools), Identity (inbound auth, outbound OAuth tokens), Code Interpreter and Browser (sandboxed tools), Policy (Cedar checks on tool calls), Observability (OpenTelemetry traces in CloudWatch), Evaluations (agent quality).
```

```card
id: dp-c-agents-classic
front: What changed for Amazon Bedrock Agents in 2026?
back: It was renamed Bedrock Agents Classic and stopped accepting new customers on 30 July 2026. Existing users keep access; AWS recommends AgentCore (with a framework or the managed harness) for new agents.
```

```reflect
prompt: "A bank wants an agent that checks a customer's transactions through an internal REST API, explains charges, and can refund up to 50 dollars. Which AgentCore pieces would you use, and which controls keep refunds safe?"
answer: "Runtime to host the agent in a VPC with one session per conversation; Gateway to expose the transactions and refund APIs as MCP tools; Identity so the agent calls them with the customer's own OAuth token; Memory for conversation context; Observability for traces. A Cedar policy at the gateway blocks refunds above 50 dollars, the refund tool's credentials allow only that action, a guardrail filters inputs and outputs, iteration and time limits stop loops, and alarms watch refund volume and tool errors."
```
