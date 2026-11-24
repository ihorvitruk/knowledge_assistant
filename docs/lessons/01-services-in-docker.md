# Lesson 1: Services in Docker

Plan step 1. Stories: 8.3, 8.4. ADR: 0001, with 0004, 0006 and 0010 for what the services do.

By the end of this lesson `docker compose up -d` starts Qdrant, Kiwix and Postgres, and
`uv run knowledge_assistant check` asks each of them a real question and reports what it found.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** The project needs three servers: Qdrant (vectors), Kiwix (Wikipedia from ZIM files) and Postgres
(chats). Installing them by hand on the Mac spreads files over the system, lets versions drift and is hard to undo.
A **container** gives each server its own small world, started from a recipe that is the same every time.

**The pieces.** An **image** is a read-only template (the program and what it needs); a **container** is one running
instance of it. A container is not a virtual machine: it is a normal process on the host's kernel, cut off by
namespaces and cgroups, so it starts in a second and idles at almost no cost. macOS is not Linux, so on a Mac all the
containers run in **one hidden Linux VM** (here Colima, 4 CPU and 8 GiB). That VM cannot use the Apple GPU, which is why
Ollama and our own model code run outside Docker.

**Reproducible and private.** Every image is pinned to an exact version (no `latest`). Ports are published as
`127.0.0.1:...`, so the services are reachable only from this laptop. Data lives in **named volumes** (the Qdrant index,
the Postgres database), which survive `docker compose down`; the ZIM files are a **read-only bind mount**. `down -v`
deletes the volumes and the data with them.

**Compose** describes the three services in one file; `docker compose up -d` starts them all.

**Running is not ready.** A container can be "Up" while the program inside has failed. So `knowledge_assistant check`
does not look at Docker; it asks each service a real question (Qdrant's version and readiness, Kiwix's count of ZIM
files, a `SELECT` in Postgres) and prints what it found and one thing to do.

**Mistakes to avoid:** `latest` tags; publishing a port on all interfaces; keeping data inside a container; trusting
"Up"; `down -v` by habit.

## Theory in detail

### The problem: servers you do not want to install

Our code needs three servers: a vector database (Qdrant), a ZIM server (Kiwix) and a relational
database (Postgres). Installing each one on the Mac by hand has costs: it spreads files over the
system, versions drift from one install to the next, two programs may want different versions of the
same library, and removing them cleanly is hard. A new person cloning the project would have to repeat
every step from a README, and get it a little different.

A container gives each server its own small world: its own files, its own network address, its own
process list, started from a recipe that is the same every time.

### Image, container, layer

- An **image** is a read-only template: the program plus everything it needs to run, built from stacked
  layers. `qdrant/qdrant:v1.20.2` is an image.
- A **container** is one running instance of an image, with a thin writable layer on top. You can
  start, stop and delete it.
- Everything written inside a container is thrown away when the container is removed. That is a feature
  for programs and a danger for data, which is why volumes exist (below).

### Container versus virtual machine

A virtual machine runs a whole operating system, kernel included, on virtual hardware. A container
runs as an ordinary process on the host's kernel, cut off from the rest by two kernel features:
namespaces (it sees only its own processes, files and network) and cgroups (it gets limited CPU and
memory). So a container starts in a second and costs almost nothing when idle: our three containers
together used about 75 MB at rest.

The catch: containers need a Linux kernel, and macOS is not Linux. On a Mac every container therefore
runs inside **one hidden Linux virtual machine**. On this laptop the VM is run by
[Colima](https://github.com/abiosoft/colima); Docker Desktop is the other common choice. Two
consequences:

- The VM gets a fixed amount of CPU and memory when it starts. Colima's default is 2 CPU and 2 GiB; we
  started it with 4 CPU and 8 GiB (`colima start --cpu 4 --memory 8`), as in the memory budget. While
  it runs, those 8 GiB are reserved.
- The VM cannot use the Apple GPU. That is why ADR 0001 keeps Ollama and our own code, which need the
  GPU, outside Docker.

### Tags and why we pin versions

An image name has a tag: `postgres:18.7`. A tag is only a label that the publisher can move to a new
image. `latest` is simply whatever was pushed last, so "the same stack as yesterday" is not guaranteed.
We pin an exact version for every image, as we pin packages in `uv.lock`. We picked `postgres:18.7` and
not the `19.0` that came out the same week: a brand-new major version has not been tested by anyone yet.
(Even an exact tag can in theory be moved; the strictest pin is the image digest, which cannot.)

### Ports

A service listens on a port inside its container. To reach it from the Mac we **publish** the port:
`"127.0.0.1:6333:6333"` means host address, host port, container port. The leading `127.0.0.1` is
important. Without it Docker publishes on every network interface, so anyone on the same Wi-Fi could
reach the database. With it the services are reachable only from this laptop, which keeps the guardrail
"nothing leaves the laptop" true in both directions.

### Volumes: where data lives

There are two kinds we use:

- A **named volume** is a folder managed by Docker inside the VM. It survives when the container is
  removed and is the right place for data we create: the Qdrant index and the Postgres database
  (`qdrant_storage`, `postgres_data`).
- A **bind mount** shows a folder from the Mac inside the container. We use it for the ZIM files that
  already sit in `library/zim`. We add `:ro`, read-only, so even a bug in the container cannot change
  or delete 57 GB of files.

Careful: `docker compose down` removes the containers and keeps the volumes, so the data survives.
`docker compose down -v` also deletes the volumes: the book index and the chats are gone.

### Compose: the recipe in one file

`docker-compose.yml` describes all three services in one file, so one command starts them all.

| Command | What it does |
| --- | --- |
| `docker compose up -d` | creates and starts everything in the background |
| `docker compose ps` | shows what is running |
| `docker compose logs kiwix` | shows the log of one service |
| `docker compose stop qdrant` / `start qdrant` | stops or starts one service |
| `docker compose down` | removes containers and network, keeps volumes |

`restart: unless-stopped` brings a service back after the VM restarts, unless we stopped it ourselves.

### The three services

| Service | Image | Port | Role | ADR |
| --- | --- | --- | --- | --- |
| Qdrant | `qdrant/qdrant:v1.20.2` | 6333 REST, 6334 gRPC | stores book passages as vectors | 0004 |
| Kiwix | `ghcr.io/kiwix/kiwix-serve:3.8.2` | 8080 | serves every `.zim` in `library/zim`: search, and the pages that citations link to | 0006 |
| Postgres | `postgres:18.7` | 5432 | chats, answers, ratings | 0010 |

The Postgres 18 image keeps its data in a versioned folder, so the volume is mounted at
`/var/lib/postgresql`, not at the older `/var/lib/postgresql/data`.

### Running is not the same as ready

A container can be "Up" while the program inside is still starting or has failed. So the `check`
command does not look at Docker at all; it asks each service the kind of question our code will ask later:

- Qdrant: `GET /` must answer like Qdrant (and give its version), then `GET /readyz` must say ready.
- Kiwix: its catalog says how many ZIM files it serves; that must equal the number of `.zim` files in
  `library/zim`. A ZIM file added after Kiwix started is not served until it restarts, and the check says so.
- Postgres: log in with the configured user and run `SELECT`.

Each failed check prints what was found and one thing to do. The Postgres password is a `SecretStr`, so
it prints as `**********` in `knowledge_assistant config` and never appears in a check result. The
password in `docker-compose.yml` and the default in the settings are the same local-only value, and a
test keeps the two copies of the ports and login from drifting apart.

## What the code does

- `docker-compose.yml`: the three services as above.
- `config.py`: a `[services]` section with the addresses, matching the compose file.
- `checks.py`: one function per service, each returning a result with a name, ok or not, what was
  found, and a hint. `run_checks` runs them all.
- `cli.py`: the `check` subcommand. It prints one line per service and exits with 0 when everything is
  ok, 1 when something failed, 2 when the settings themselves are invalid.
- Tests: the checks run against small fake HTTP servers, so they never depend on the real services; the
  compose file is tested as code (pinned images, localhost-only ports, named volumes, read-only ZIM
  mount, settings in step with the ports).

## Check

Docker must be running. On this laptop that means Colima:

```bash
colima list
```

Shows the profile `default` as `Running`, with 4 CPUs and 8GiB. If it is stopped:

```bash
colima start
```

Start the services. The first time, Docker downloads the images.

```bash
docker compose up -d
```

```bash
docker compose ps
```

Three services, all `Up`, ports bound to `127.0.0.1`.

```bash
uv run knowledge_assistant check
```

Prints three `ok` lines and exits with 0, for example `13 ZIM files served at http://localhost:8080`.

Now stop one service and see the check fail with a hint:

```bash
docker compose stop qdrant
uv run knowledge_assistant check
```

The `qdrant` line says `FAIL`, with `what to do: start the services with: docker compose up -d`, and
the exit code is 1. Start it again:

```bash
docker compose start qdrant
```

Last, see that data survives. This writes a row, removes the containers, starts them again and reads
the row back:

```bash
docker compose exec postgres psql -U knowledge_assistant -c "create table marker(note text); insert into marker values ('still here');"
docker compose down
docker compose up -d
docker compose exec postgres psql -U knowledge_assistant -c "select note from marker;"
docker compose exec postgres psql -U knowledge_assistant -c "drop table marker;"
```

The row is still there after `down` and `up`, because the data lives in the named volume.

When you are done for the day, the services can keep running; they use about 75 MB. To free the 8 GiB of the
VM, run `colima stop`; `colima start` brings it back with the same settings.

## Interview angle

**What is the difference between a container and a virtual machine?**

A virtual machine includes its own operating system kernel and runs on virtual hardware: strong
isolation, but heavy and slow to start. A container is a normal process on the host's kernel, isolated
by namespaces (what it can see) and cgroups (what it can use): light, starts in a second, but it shares
the host kernel, so a Linux container needs a Linux kernel. On a Mac that means a Linux VM underneath
all the containers.

**Why pin image versions instead of using `latest`?**

`latest` is just a tag that moves to whatever was pushed last, so the same file can start different
software on different days, and an upgrade can arrive unannounced, including a major version that
changes the data format. A pinned tag makes the stack reproducible and makes upgrades a deliberate,
reviewed change. The strictest form pins the digest, which cannot be moved.

**What is the difference between a named volume and a bind mount, and what does `docker compose down -v` do?**

A named volume is managed by Docker and is the right home for data the container creates, such as a
database. A bind mount maps a specific folder from the host into the container, right for files that
already exist on the host, such as our ZIM files. Plain `down` removes containers but keeps volumes;
`down -v` removes the volumes too, which destroys the data.

**Why publish a port as `127.0.0.1:5432:5432` and not `5432:5432`?**

Without the address Docker publishes on all network interfaces, so anyone who can reach the machine can
reach the database. Binding to `127.0.0.1` limits access to the machine itself. For a single-user
local tool that is the right default, and it matches the rule that nothing leaves the laptop.

**Why can Ollama not run in Docker on a Mac?**

Containers share the kernel of the Linux VM, not macOS, and that VM has no access to the Apple GPU. A
model in Docker would run on the CPU only. Ollama therefore runs natively on macOS, where it can use
the GPU.

**Why does the check ask the service a real question instead of looking at the container status?**

"Up" only says the process started. The service may still be loading, may have crashed in a way Docker
does not notice, or the port may belong to something else. A real question (a version, a count of
files, a login) proves the service works the way our code will use it.
