# Architecture

CloudLearn is three processes: the web app, the lab runner and an AWS emulator. In Docker
Compose each is a container; `cloudlearn dev` runs the first two in one process for local
development.

```mermaid
flowchart LR
  browser[Browser<br/>lessons · reviews · exams · lab IDE]
  subgraph app [app container]
    web[FastAPI web app<br/>pages, JSON API, WebSocket relay]
    db[(SQLite<br/>progress)]
  end
  subgraph runner [runner container]
    api[Runner API]
    pty[Terminals - bash on a PTY]
    lsp[Language servers<br/>terraform-ls, basedpyright]
    tools[terraform, aws, python + boto3]
  end
  mock[AWS emulator<br/>Floci / Moto / LocalStack]
  courses[/courses folder/]

  browser -- HTTP + WebSocket --> web
  web --> db
  web -- HTTP + WebSocket, shared secret --> api
  api --> pty & lsp & tools
  tools -- AWS APIs --> mock
  courses -. read-only .-> web
  courses -. read-only .-> api
```

## Web app (`cloudlearn.web`)

FastAPI with server-rendered Jinja2 templates and small Alpine.js components; no build step.
Browser libraries (Monaco, xterm.js, Alpine.js, Mermaid) are downloaded from the npm registry
by `cloudlearn fetch-assets` and checked against pinned SHA-512 hashes.

- **Content** (`cloudlearn.content`) is loaded from the course folders into an in-memory
  catalog, validated with pydantic models, and reloaded when files change. Errors are
  collected and shown rather than raised.
- **Learning** (`cloudlearn.learning`): the FSRS scheduler (`srs.py`), the review queue with
  interleaving and same-session relearning (`review.py`), practice exams sampled by domain
  weight (`exam.py`), statistics (`stats.py`) and gamification (`gamification.py`).
- **Storage** is one SQLite file (`CLOUDLEARN_DATA_DIR/cloudlearn.db`): item states, the review
  log, lesson/lab/exam progress, XP events, achievements, notes and preferences. Content is
  never copied into the database; progress refers to content by id. Settings → Export/Import
  moves everything as one JSON file.
- The **lab pages** relay the terminal and language-server WebSockets to the runner, so the
  browser only ever talks to the app.
- **Themes** are CSS variables in `static/css/app.css`: dark (the default), light, or the
  operating system's choice. The choice is kept in the browser's local storage and applied
  before the stylesheet loads. Monaco, xterm.js, Mermaid and the syntax highlighting read the
  same variables, so the editor, terminal, diagrams and code blocks follow a theme switch
  without a reload.

### Review scheduling

Every question and flashcard is a review item. Completing a lesson adds its inline questions
and cards to the queue; completing the last lesson of a module also adds the module's
`questions.yaml` and `cards.yaml`. Reviews introduce at most "new items per day" (Settings)
items for the first time each day. Each answer becomes an
FSRS rating: a wrong answer is *Again*; a right answer is *Good*, or *Hard* when you said you
were not sure. Flashcards are rated by the learner. A failed item comes back in the same
session after a short delay (successive relearning). The queue avoids two items from the same
module in a row and mixes new items in among due reviews (interleaving).

### Gamification

Deliberately light (see [learning-science.md](learning-science.md)): XP for effortful actions
(reviews, reflections, free recall, lessons, labs, exams), levels, a daily XP goal, a streak
with earned freezes, and achievements. XP never depends on being right, so self-grading stays
honest, and nothing is locked or taken away.

## Lab runner (`cloudlearn.runner`)

A separate FastAPI service that owns everything that executes code:

- **Workspaces**: one folder per lab (`CLOUDLEARN_WORKSPACES_DIR/<course>/<lab>`), created from
  the lab's `starter/` files. All file operations are confined to the workspace.
- **Terminals**: an interactive bash on a pseudo-terminal per lab, kept alive across page
  reloads (with scrollback) and closed after 30 idle minutes.
- **Checks**: commands run in the workspace with a timeout; output and exit code go back to
  the app, which awards XP when all pass.
- **Language servers**: `terraform-ls` and `basedpyright`, started per WebSocket connection.

AWS tools in the runner get `AWS_ENDPOINT_URL`, dummy credentials and a region pointing at the
emulator, so `terraform`, `aws` and boto3 work unchanged and never reach a real account.

### Language server bridge

The IDE uses Monaco's built-in LSP client (`monaco.lsp.MonacoLspClient`) over a WebSocket.
That client is generic: it initialises without a workspace, syncs every open editor model
and registers providers for every language. `cloudlearn/runner/lsp.py` sits between it and
each server and:

1. injects the workspace folder and settings into `initialize`;
2. turns the server's capabilities into registrations scoped to the server's languages, so
   terraform-ls and basedpyright can share one page;
3. forwards only documents in the server's languages, and maps the client's lower-cased file
   URIs back to the real names on disk;
4. answers server requests the client has no handler for (`workspace/configuration`, refresh
   requests, ...). Monaco would answer them with an error, which makes basedpyright exit;
5. turns errors on read-only requests (hover over a comment, ...) into empty results, which
   Monaco would otherwise surface as uncaught exceptions.

## AWS emulator

Any emulator that speaks the AWS APIs on one endpoint works: Floci (default, MIT licensed, no
account needed), Moto or LocalStack (`compose.moto.yaml`, `compose.localstack.yaml`). The app
detects which one is running, shows its status in the lab header and can reset it.

Some AWS SDK calls put the account id in front of the host name (Terraform's AWS provider
calls S3 Control at `000000000000.<endpoint host>`). In Compose the emulator has network
aliases for that. Outside Docker the endpoint is `localhost`, so `000000000000.localhost` must
resolve to 127.0.0.1. Some systems resolve every `*.localhost` name that way (Linux with
systemd-resolved, for example). If `terraform apply` fails to look up `000000000000.localhost`,
add `127.0.0.1 000000000000.localhost` to `/etc/hosts`.

## Security model

CloudLearn is a single-user tool for your own computer, and the runner executes whatever the
learner types. The design keeps that power away from anyone else:

- Compose publishes the app on `127.0.0.1` only, and the runner on no port at all.
- The app accepts only its own host names (`CLOUDLEARN_ALLOWED_HOSTS`), against DNS
  rebinding, and refuses cross-site requests and cross-origin WebSockets.
- The runner requires a shared secret. In Compose it creates a random one on first start in a
  volume shared with the app; `cloudlearn dev` makes a new one for every run. It also refuses
  any request that carries browser headers (`Origin`, `Sec-Fetch-Site`).
- Both containers run as an unprivileged user. Course folders are mounted read-only.
- The emulator gets no Docker socket unless you add it: that socket gives full control over
  Docker on the host.

Do not expose CloudLearn to a network you do not trust: it has no user accounts.
