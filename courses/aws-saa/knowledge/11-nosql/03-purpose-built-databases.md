---
title: Purpose-built databases
minutes: 20
objectives:
  - Match a data model and access pattern to a purpose-built AWS database
  - Recognize the keywords that point to each database in exam scenarios
  - Know which services are closed to new customers and what replaces them
key_points:
  - Relational (RDS, Aurora) for joins and transactions; key-value (DynamoDB) for massive scale with known access patterns
  - Document — Amazon DocumentDB (MongoDB-compatible); wide-column — Amazon Keyspaces (Cassandra-compatible)
  - Graph — Amazon Neptune for relationships such as social networks, fraud rings and recommendations
  - Time series — Amazon Timestream for InfluxDB; search and log analytics — Amazon OpenSearch Service
  - In-memory — ElastiCache and MemoryDB; data warehouse — Amazon Redshift
pretest: [pb-graph, pb-mongodb]
---

AWS's advice is to pick the database that fits each workload's data model instead of forcing
everything into one engine. A modern application often uses several.

| Data model | Service | Typical scenario keywords |
|---|---|---|
| Relational | **RDS**, **Aurora** | Joins, transactions, existing SQL application, referential integrity |
| Key-value | **DynamoDB** | Massive scale, millisecond latency, serverless, known access patterns, shopping carts, sessions |
| Document | **DocumentDB** | MongoDB compatibility, JSON documents, content catalogs, user profiles |
| Wide-column | **Keyspaces** | Apache Cassandra workloads, CQL, serverless Cassandra |
| Graph | **Neptune** | Highly connected data — social networks, fraud detection, knowledge graphs, recommendations |
| Time series | **Timestream for InfluxDB** | IoT sensor data, metrics, InfluxDB compatibility |
| In-memory | **ElastiCache**, **MemoryDB** | Caching, microsecond latency, leaderboards, sessions |
| Search | **OpenSearch Service** | Full-text search, log analytics, dashboards (OpenSearch Dashboards) |
| Data warehouse | **Redshift** | SQL analytics over large historical data, BI, columnar storage |

## Notes on each

- **Amazon DocumentDB** stores JSON documents with MongoDB-compatible APIs. Like Aurora, it
  separates compute from storage (six copies across three AZs) and adds up to 15 replicas;
  **elastic clusters** shard for very large workloads.
- **Amazon Keyspaces** is serverless and Cassandra-compatible: existing CQL code and drivers work,
  with on-demand or provisioned capacity and no nodes to manage.
- **Amazon Neptune** supports the Gremlin, openCypher and SPARQL query languages. Traversing
  "friends of friends who bought X" is a single fast query in a graph and a chain of expensive
  joins in SQL. **Neptune Serverless** and **Neptune Analytics** cover variable and analytical
  workloads.
- **Amazon Timestream for InfluxDB** runs managed InfluxDB for time-series data. Timestream for
  LiveAnalytics closed to new customers in June 2025; InfluxDB is the recommended choice for new
  workloads.
- **Amazon OpenSearch Service** indexes text and logs for search and analytics; it also offers a
  serverless option and vector search.
- **Amazon QLDB** (ledger database) reached end of support in July 2025; AWS points ledger
  use cases to Aurora PostgreSQL.

:::exam
Read the scenario for the **data model** and **compatibility** words: "MongoDB" → DocumentDB,
"Cassandra" → Keyspaces, "relationships", "graph", "fraud ring" → Neptune, "full-text search" →
OpenSearch, "time-series IoT" → Timestream for InfluxDB, "SQL joins and ACID" → RDS/Aurora,
"millions of requests per second, single-digit milliseconds" → DynamoDB.
:::

```card
id: c-pb-keywords
front: MongoDB, Cassandra, graph, full-text search — which AWS databases?
back: DocumentDB (MongoDB-compatible), Keyspaces (Cassandra-compatible), Neptune (graph), OpenSearch Service (search and log analytics).
```

```question
id: pb-fraud-ring
prompt: >-
  A bank wants to detect fraud rings by finding accounts that share devices, addresses and phone
  numbers several hops apart, in real time as transactions arrive. Which database fits BEST?
choices:
  - text: Amazon Neptune
    correct: true
  - text: Amazon DynamoDB
    why: Multi-hop relationship traversals would need many sequential lookups.
  - text: Amazon RDS for MySQL
    why: Several hops mean chains of self-joins that slow down sharply as data grows.
  - text: Amazon Timestream for InfluxDB
    why: A time-series database, not built for relationships.
explanation: Graph databases traverse relationships between entities efficiently.
```

```question
id: pb-iot-metrics
prompt: >-
  Thousands of factory sensors send temperature readings every second. Engineers need fast queries
  over recent readings and downsampled history, and already use InfluxDB tools. Which service fits?
choices:
  - text: Amazon Timestream for InfluxDB
    correct: true
  - text: Amazon Neptune
    why: A graph database.
  - text: Amazon DocumentDB
    why: A document database without time-series features.
  - text: Amazon QLDB
    why: A ledger database that has reached end of support.
explanation: Timestream for InfluxDB is managed InfluxDB, built for time-series data.
```

```reflect
prompt: An application stores products in Aurora, sessions in ElastiCache, the product search index in OpenSearch and clickstream events in DynamoDB. A colleague calls this "database sprawl". How do you justify it, and what are the costs?
answer: >-
  Each store fits its job: relational integrity for products, microsecond sessions, full-text
  relevance for search, and massive write scale for events. One engine would be worse at most of
  them. The costs are more services to secure, monitor and back up, data to keep in sync (for
  example, streaming product changes to OpenSearch), and more skills on the team. It is worth it
  when the workloads are large enough to feel the difference.
```
