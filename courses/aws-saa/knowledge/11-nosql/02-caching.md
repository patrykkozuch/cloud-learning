---
title: Caching with DAX, ElastiCache and MemoryDB
minutes: 20
objectives:
  - Decide where a cache helps — in front of DynamoDB, a relational database, or at the edge
  - Choose between DAX, ElastiCache for Valkey or Redis OSS, ElastiCache for Memcached and MemoryDB
  - Apply lazy loading, write-through and TTLs, and keep sessions out of web servers
key_points:
  - DAX is an in-memory, API-compatible cache for DynamoDB with microsecond reads and almost no code change
  - ElastiCache (Valkey, Redis OSS, Memcached) caches query results, sessions and computed data for any database
  - Lazy loading fills the cache on misses; write-through updates it on every write; TTLs bound staleness
  - Valkey and Redis OSS add replication, Multi-AZ failover, persistence and data structures; Memcached is simple and multithreaded
  - MemoryDB is a durable in-memory database, not just a cache
pretest: [cache-dax, cache-sessions]
---

A cache keeps frequently read data in memory, close to the application. It cuts read latency
from milliseconds to microseconds or sub-milliseconds, and takes load — and cost — off the
database. Caching only helps when the same data is **read often** and can be **slightly stale**.

## Choosing a cache

| Service | What it is | Choose it for |
|---|---|---|
| **DynamoDB Accelerator (DAX)** | In-memory cache cluster that speaks the DynamoDB API | Read-heavy DynamoDB tables needing microsecond reads, with minimal code change |
| **ElastiCache for Valkey / Redis OSS** | Managed in-memory data store with replication, Multi-AZ failover, backups, rich data types | Caching query results, sessions, leaderboards (sorted sets), rate limiting, pub/sub |
| **ElastiCache for Memcached** | Simple, multithreaded in-memory key-value cache, no replication or persistence | A plain object cache that scales out and can be lost |
| **ElastiCache Serverless** | Any of the engines without nodes to size | Spiky or unknown cache load |
| **Amazon MemoryDB** | Durable in-memory database (Valkey / Redis OSS compatible), Multi-AZ transaction log | Microsecond reads **as the primary database**, where data must not be lost |
| **Amazon CloudFront** | Content delivery network | Caching HTTP responses at the edge, near users |

**Valkey** is the open-source fork of Redis that ElastiCache and MemoryDB offer at a lower
price than Redis OSS; applications use the same clients and commands.

```question
id: cache-leaderboard
prompt: >-
  A mobile game needs a real-time leaderboard of the top 100 players among millions, updated
  thousands of times per second, with sub-millisecond reads. What should store it?
choices:
  - text: Amazon ElastiCache for Valkey, using a sorted set
    correct: true
  - text: ElastiCache for Memcached
    why: Memcached stores plain values and has no sorted data structures.
  - text: An RDS table with an index on the score
    why: Sorting millions of rows on every update and read is far slower.
  - text: Amazon S3 with S3 Select
    why: Object storage is not built for thousands of updates per second.
explanation: Valkey and Redis OSS sorted sets keep members ordered by score with fast updates and range reads.
```

## Caching strategies

- **Lazy loading (cache-aside)**: read from the cache; on a **miss**, read the database and put
  the result in the cache. Only requested data is cached, and a cache failure is not fatal — but
  the first read is slow and data can go stale.
- **Write-through**: whenever the application writes to the database, it also updates the cache.
  Data is never stale, but every write costs more and rarely read data fills the cache.
- **Time to live (TTL)**: give every cache entry an expiry, so stale data ages out. Combine TTLs
  with either strategy.
- **Eviction**: when memory fills, the cache evicts entries (for example, least recently used).
  Frequent evictions mean the cache is too small.

DAX handles all of this for DynamoDB: it is a **read-through/write-through** cache in front of
the table.

## Sessions and state

Storing user sessions on the web servers ties users to one instance (sticky sessions) and loses
them on scale-in or failure. Keep **sessions in ElastiCache or DynamoDB** so that any instance can
serve any request — the web tier becomes **stateless** and can scale and fail freely.

:::exam
"Microsecond reads for DynamoDB, minimal code changes" → **DAX**. "Reduce read load on RDS /
cache query results" → **ElastiCache** (lazy loading). "Shared session store for an Auto Scaling
group" → **ElastiCache** or **DynamoDB**. "Durable in-memory primary database" → **MemoryDB**.
"Multi-AZ, failover, persistence, sorted sets" rules out **Memcached**.
:::

```card
id: c-cache-strategies
front: Lazy loading or write-through?
back: Lazy loading — fill the cache on a miss; caches only what is read; can serve stale data. Write-through — update the cache on every write; never stale; extra write work and cached data that may never be read. Add TTLs to both.
```

```question
id: cache-rds-offload
prompt: >-
  A product catalog on RDS for PostgreSQL receives the same few thousand product queries
  repeatedly, and its CPU runs above 90%. Prices may be up to five minutes old on the website.
  What is the MOST effective solution?
choices:
  - text: Cache query results in ElastiCache with lazy loading and a five-minute TTL
    correct: true
  - text: Put DynamoDB Accelerator (DAX) in front of the RDS database
    why: DAX works only with DynamoDB.
  - text: Increase the RDS backup retention period
    why: Backups do not reduce query load.
  - text: Convert the instance to Multi-AZ
    why: The standby does not serve reads.
explanation: A cache absorbs repeated reads; a TTL keeps data within the allowed staleness.
```

```reflect
prompt: A cache in front of the database improved latency, but after a cache cluster restart the database was overwhelmed and fell over. What happened, and how would you design against it?
answer: >-
  With lazy loading, an empty cache sends every request to the database at once (a cold cache or
  thundering herd). Mitigations: a replicated, Multi-AZ cache so a node failure does not empty it;
  warming the cache before switching traffic; request coalescing so only one miss per key reaches
  the database; staggered TTLs with jitter; and a database sized — or protected with throttling —
  to survive a cold start.
```
