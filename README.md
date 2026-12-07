# CloudLearn

A self-hosted study app for cloud certifications and infrastructure as code. It comes with a
full **Terraform** course (14 modules and 18 labs, from your first resource to tested modules,
pipelines and a capstone, covering the Terraform Associate 004 objectives) and a full course
for **AWS Certified Solutions Architect – Associate** (SAA-C03: 21 modules and 27 labs across
all four exam domains, from IAM and VPC design to resilience, cost optimization and a capstone
architecture review, with a domain-weighted practice exam). Courses are plain folders, so
adding one for another exam or tool means adding files, not code.

It also includes a full course for **AWS Certified Machine Learning Engineer – Associate**
(MLA-C02): 16 modules from data preparation to deploying, monitoring and securing ML and
generative AI workloads, with a domain-weighted practice exam and 15 labs.

- **Knowledge module**: Markdown lessons with warm-up questions, inline questions, flashcards,
  self-explanation prompts and a free-recall step. Every question and card then goes into
  spaced review (FSRS), and timed practice exams are weighted by exam domain.
- **Practical module**: hands-on labs in a browser IDE with a Monaco editor, IntelliSense for
  Terraform (terraform-ls) and Python (basedpyright with boto3 types), a real terminal, toolbar
  actions and automatic checks. Labs run against a free local AWS emulator
  ([Floci](https://github.com/floci-io/floci) by default; Moto or LocalStack work too), so
  nothing touches a real AWS account or costs money.
- **Built on learning research**: retrieval practice, spacing, successive relearning,
  pretesting, interleaving, self-explanation, confidence ratings and worked examples that
  fade into challenges. [docs/learning-science.md](docs/learning-science.md) gives the evidence
  for each and where the app uses it.
- **Light gamification**: XP for effort, levels, a daily goal, a streak with freezes and
  achievements. No leaderboards and no penalties.
- **Dark theme** by default, editor and terminal included. Switch to light, or follow your
  system, with the button in the top bar or under **Settings → Appearance**.

![Dashboard: today's reviews, streak, daily goal and course progress](docs/images/dashboard.png)

![Lab IDE: Terraform completion in the editor, a plan in the terminal, instructions alongside](docs/images/lab-ide.png)

## Quick start (Docker)

You need Docker with Compose v2.

```bash
docker compose up --build
```

Open <http://localhost:8000>. The first build takes a few minutes (it downloads Terraform,
terraform-ls, the AWS CLI and the editor libraries); later starts take seconds. Start a
lesson from the dashboard, or open **Labs**.

Three containers run:

| Service | What it does |
|---|---|
| `app` | The web app, on `127.0.0.1:8000` |
| `runner` | Lab terminals, language servers and checks. Not reachable from outside |
| `cloudmock` | The AWS emulator (Floci). Also on `127.0.0.1:4566` for your own tools |

Your progress, lab files, downloaded Terraform providers and emulated AWS resources are kept in
Docker volumes, so they survive restarts and rebuilds. `docker compose down -v` deletes them.
Use **Settings → Export** for a backup of your progress.

Settings go in a `.env` file next to `compose.yaml` (see [.env.example](.env.example)), for
example your time zone (`CLOUDLEARN_TIMEZONE=Europe/Warsaw`), which decides when your day
starts for streaks.

### Another emulator

```bash
docker compose -f compose.yaml -f compose.moto.yaml up --build         # Moto
docker compose -f compose.yaml -f compose.localstack.yaml up --build   # LocalStack (needs LOCALSTACK_AUTH_TOKEN)
```

Floci is the default because it is free, needs no account and covers the most APIs. The
sample labs are tested against it. Services that run containers (Lambda, EC2, RDS, ECS) need
the Docker socket mounted into the emulator: see the comment in `compose.yaml` first.

## Running without Docker

For working on the app or writing courses with fast reloads. You need
[uv](https://docs.astral.sh/uv/), and for labs Terraform, terraform-ls, the AWS CLI and an
emulator. On Linux, `PREFIX=$HOME/.local python3 docker/install-tools.py` installs the first
three (pinned, checksum-verified) into `~/.local/bin`.

```bash
uv sync --extra runner                   # Python dependencies, including the lab tools
uv run cloudlearn fetch-assets           # editor and UI libraries (once)
docker run -d --name floci -p 127.0.0.1:4566:4566 floci/floci:2.6.0
uv run cloudlearn dev                    # app + runner on http://localhost:8000
```

Terraform's AWS provider calls S3 Control at `000000000000.localhost`. If `terraform apply`
fails to look that name up, add `127.0.0.1 000000000000.localhost` to `/etc/hosts`.

## Adding courses

```bash
uv run cloudlearn new-course aws-sysops --title "AWS SysOps Administrator – Associate"
uv run cloudlearn new-lab courses/aws-sysops cloudwatch-alarms
uv run cloudlearn validate
```

A course is a folder with a `course.yaml`, lessons and question banks under `knowledge/`,
and labs under `labs/`. The app reloads changes within seconds.
[docs/course-authoring.md](docs/course-authoring.md) describes every file and field.

You can keep courses elsewhere, for example in a private repository:
`CLOUDLEARN_COURSES_DIRS=/path/to/my-courses:/path/to/more` (for Docker, change the
`./courses` mounts in `compose.yaml`, in both `app` and `runner`).

## Configuration

Environment variables (or a `.env` file):

| Variable | Default | Meaning |
|---|---|---|
| `CLOUDLEARN_COURSES_DIRS` | `courses` | Course folders, or folders of courses, separated by `:` or `,` |
| `CLOUDLEARN_DATA_DIR` | `.data` | Where the SQLite database lives |
| `CLOUDLEARN_WORKSPACES_DIR` | `.data/workspaces` | Lab workspaces (runner) |
| `CLOUDLEARN_CLOUD_ENDPOINT` | `http://localhost:4566` | AWS emulator endpoint; empty disables it |
| `CLOUDLEARN_TIMEZONE` | `$TZ`, else UTC | Time zone for "today", streaks and the daily goal |
| `CLOUDLEARN_ALLOWED_HOSTS` | `localhost,127.0.0.1,app` | Host names the app answers to; add a LAN name to use it from another device |
| `CLOUDLEARN_RUNNER_URL` | `http://127.0.0.1:8001` | Where the app finds the runner |
| `CLOUDLEARN_RUNNER_TOKEN` | (none) | Shared secret between app and runner |
| `CLOUDLEARN_RUNNER_TOKEN_FILE` | (none) | Alternative: a file the runner fills with a random secret on first start |
| `CLOUDLEARN_CHECK_TIMEOUT` | `180` | Seconds a lab check may run |
| `CLOUDLEARN_CONTENT_RELOAD_INTERVAL` | `2` | Seconds between checks for changed course files; `0` turns reloading off |

Study preferences (daily goal, new items per day, target retention, optional lesson steps)
are in the app under **Settings**.

## Project layout

```
src/cloudlearn/
  content/      course loader, schemas, Markdown rendering, scaffolding
  learning/     FSRS scheduling, review queue, exams, statistics, gamification
  web/          FastAPI app: routes, templates, static files, lab IDE
  runner/       lab runner: workspaces, terminals, checks, language-server bridge
  checks.py     helpers for lab check scripts
  cli.py        the `cloudlearn` command
courses/        sample courses
docker/         tool installer for the runner image
docs/           learning science, course authoring, architecture
tests/
```

[docs/architecture.md](docs/architecture.md) explains how the pieces fit together, including
the security model: CloudLearn is a single-user app for your own computer and has no logins,
so do not expose it to networks you do not trust.

## Development

```bash
uv sync --extra runner
uv run pytest                  # tests; Terraform and language-server tests need the tools installed
uv run ruff check src tests
```
