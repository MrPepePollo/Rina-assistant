# Graph memory vs plain SQLite for Rina (single-user local assistant, 8B model in Ollama), state as of 31 October 2026

Evidence labels used below: **[vendor]** means the project's owner reports it about its own system. **[contributor]** means a third-party GitHub report. **[academic]** means an arXiv or ACL paper, with conflicts noted where they exist. **[tested here]** means I ran it in an in-memory SQLite database (3.54.0) during this research; nothing was installed. GitHub figures come from the GitHub API on 2026-10-31.

## What do the leading projects do, how active are they, and what do they need?

### Takeaway
The field is very active, but the projects that really extract graphs (Graphiti, Cognee, LightRAG) depend on structured LLM extraction, and their own docs or issue trackers show this is the weak point with small local models. Mem0, the most-starred general option, removed graph memory from its open-source package in v3. Star counts are a poor signal here: the fastest risers are coding-agent tools or verbatim stores, not conversational graph memory.

### Cited Findings

Conversational and agent memory projects:

| Project | Stars | Latest release | Licence | Storage needed | Fully local with Ollama? | What it does |
|---|---|---|---|---|---|---|
| [Graphiti](https://github.com/getzep/graphiti) | 32,377 | v0.31.2, 2026-10-20 | Apache-2.0 | Neo4j, FalkorDB or Neptune; embedded option `falkordblite`; Kuzu deprecated | Works through `OpenAIGenericClient`, with known problems (see next section) | Temporal context graph, LLM-extracted, facts with validity windows |
| [Zep](https://github.com/getzep/zep) | 4,984 | zep-ingest-v0.4.0, 2026-10-14 | Apache-2.0 (repo) | Hosted platform on Zep's own "Konig" graph service | No, the product is a managed service | Enterprise context layer built around Graphiti |
| [Cognee](https://github.com/topoteretes/cognee) | 32,941 | v1.6.6, 2026-10-29 | Apache-2.0 | Embedded by default: SQLite, LanceDB, Ladybug | Yes, including a keyless GLiNER mode since v1.6.0 | Document and conversation ingestion to a graph plus vectors |
| [Mem0](https://github.com/mem0ai/mem0) | 68,129 | ts-v3.3.1, 2026-09-25 | Apache-2.0 | Vector store plus SQLite history; graph drivers removed from OSS | Yes per [its Ollama docs](https://docs.mem0.ai/components/llms/models/ollama), which require tool-capable models; default is OpenAI | One-call fact extraction, ADD-only, with entity linking as a ranking signal |
| [LightRAG](https://github.com/HKUDS/LightRAG) | 40,446 | v1.5.7, 2026-09-02 | MIT | Default is in-memory JSON, NanoVectorDB, NetworkX; Postgres recommended for production | Supported, but with a high model floor | Graph RAG over documents, not conversation memory |
| [Letta](https://github.com/letta-ai/letta) | 25,296 | 0.16.8, 2026-05-14 | Apache-2.0 | V1 server retired to an archive branch | Not verified for the new harness | Self-editing agent memory; moved to a harness |
| [letta-code](https://github.com/letta-ai/letta-code) | 3,744 | v0.34.36, 2026-10-31 | Apache-2.0 | npm harness with App Server | Not verified | Current Letta source |
| [Memobase](https://github.com/memodb-io/memobase) | 2,942 | No GitHub release; last push 2026-01-11 | Apache-2.0 | FastAPI, Postgres, Redis | Has an Ollama tutorial | User profile plus event timeline, buffered outside the hot path |
| [MemOS](https://github.com/MemTensor/MemOS) | 12,202 | v2.0.34, 2026-09-23 | Apache-2.0 | Self-host needs Neo4j and Qdrant; local plugin uses SQLite | Local plugin targets OpenClaw, Hermes, DeepSeek Harness | Inspectable graph-structured memory API |
| [Basic Memory](https://github.com/basicmachines-co/basic-memory) | 4,419 | v1.0.0, 2026-10-29 | AGPL-3.0 | Markdown files, SQLite or Postgres, FastEmbed | Not LLM-dependent for its own storage | Markdown notes; the graph comes from wikilinks and observations written by the calling AI |
| [MemPalace](https://github.com/MemPalace/mempalace) | 60,167 | v3.11.0, 2026-10-14 | MIT | ChromaDB default, or `sqlite_exact`; temporal graph on SQLite | Raw mode uses no LLM | Verbatim storage with hierarchical metadata filters |
| [supermemory](https://github.com/supermemoryai/supermemory) | 31,475 | server-v0.0.9, 2026-10-12 | MIT | Not reviewed | Not reviewed | Not reviewed in depth |
| [TencentDB Agent Memory](https://github.com/TencentCloud/TencentDB-Agent-Memory) | 30,283 | Created 2026-04-07 | Not reviewed | Not reviewed | Not reviewed | Team-level memory hub; 2026 newcomer |
| [memU](https://github.com/NevaMind-AI/memU) | 14,583 | v1.5.1, 2026-03-23 | "Other" per GitHub API | Not reviewed | Not reviewed | Not reviewed in depth |
| [EverOS](https://github.com/EverMind-AI/EverOS) (redirect from EverMemOS) | 13,729 | v1.5.1, 2026-10-22 | Apache-2.0 | Not reviewed | Not reviewed | Not reviewed in depth |
| [neo4j-labs/agent-memory](https://github.com/neo4j-labs/agent-memory) | 597 | Created 2026-01-06 | Not reviewed | Neo4j | Not reviewed | Graph-native memory; 2026 newcomer |

Embedded engines and SQLite building blocks:

| Project | Stars | Latest | Licence | Note |
|---|---|---|---|---|
| [Kuzu](https://github.com/kuzudb/kuzu) | 4,017 | v0.11.3, 2025-10-10 | MIT | Archived; Graphiti has deprecated its driver |
| [LadybugDB](https://github.com/LadybugDB/ladybug) | 1,893 | v0.22.1, 2026-10-28 | MIT | Active embedded Cypher database, Cognee's default graph store |
| [FalkorDB](https://github.com/FalkorDB/FalkorDB) | 10,505 | v6.0.3, 2026-10-22 | SSPL v1 (licence text read through the GitHub API) | Server, usually run in Docker |
| [falkordblite](https://github.com/FalkorDB/falkordblite) | 62 | Pushed 2026-10-28 | NOASSERTION in the GitHub API | Embedded FalkorDB for Python; Graphiti pins `redis<9` for it |
| [sqlite-vec](https://github.com/asg017/sqlite-vec) | 8,230 | v0.1.9, 2026-03-31; last commit 2026-05-18 | Apache-2.0 | Still pre-1.0; 246 open issues |
| [sqlite-vector](https://github.com/sqliteai/sqlite-vector) | 1,201 | Pushed 2026-09-11 | Apache-2.0 per GitHub API | Alternative vector extension |
| [GraphQLite](https://github.com/colliery-io/graphqlite) | 523 | v0.12.0, 2026-10-17 | Not reviewed | SQLite extension adding Cypher and graph algorithms |
| [simple-graph](https://github.com/dpapathanasiou/simple-graph) | 1,527 | Last push 2025-02-15 | Not reviewed | SQLite graph pattern, inactive |

Code-graph and coding-agent memory tools:

| Project | Stars | Latest | Licence | Note |
|---|---|---|---|---|
| [graphify](https://github.com/Graphify-Labs/graphify) | 139,568 | v0.9.99, 2026-10-30 (created 2026-04-03) | Apache-2.0 | Tree-sitter AST map of a repository, no LLM for code; LLM only for docs and media; paid cloud product attached |
| [claude-mem](https://github.com/thedotmack/claude-mem) | 106,551 | v15.7.0, 2026-10-30 | Apache-2.0 | SQLite with FTS5 plus Chroma |
| [GitNexus](https://github.com/abhigyanpatwari/GitNexus) | 48,140 | v1.6.12, 2026-09-12 | PolyForm Noncommercial | Code graph |
| [codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) | 47,877 | Created 2026-02-24 | Not reviewed | Code, docs and infrastructure graph |
| [code-review-graph](https://github.com/tirth8205/code-review-graph) | 32,512 | v2.3.9, 2026-09-18 | MIT | Code graph |
| [Engram](https://github.com/Gentleman-Programming/engram) | 7,706 | v3.6.0, 2026-10-24 | MIT | Go binary on SQLite and FTS5, with no graph at its core |
| [memtrace](https://github.com/syncable-dev/memtrace-public) | 508 | Created 2026-04-11 | Not reviewed | Bi-temporal structural graph with zero LLM calls, for code |

Key facts behind those tables:
- Mem0's migration guide says ["Graph memory is removed from OSS"](https://docs.mem0.ai/migration/oss-v2-to-v3). The `graph_store` drivers for Neo4j, Memgraph, Kuzu, Apache AGE and Neptune are gone, and graph is now a platform feature.
- Graphiti lists its backends as [Neo4j, FalkorDB or Neptune, with Kuzu deprecated because upstream is unmaintained](https://github.com/getzep/graphiti). Its `pyproject` offers a [`falkordblite` extra requiring Python 3.12 or later](https://github.com/getzep/graphiti/blob/main/pyproject.toml).
- Cognee's Ollama guide says [Ladybug is the default graph store, LanceDB the vector store and SQLite the metadata store, and uses `llama3.1:8b` with `nomic-embed-text`](https://docs.cognee.ai/guides/local-ollama). It calls llama3.1 a recommended model for structured extraction **[vendor]**.
- Cognee's [v1.6.0 of 2026-09-18 added keyless local building with GLiNER](https://github.com/topoteretes/cognee), where LLM-dependent stages are skipped. The code sits under a [`gliner_demo` path](https://github.com/topoteretes/cognee/tree/main/cognee/tasks/graph/gliner_demo).
- LightRAG states its [default stores are in-memory and "not suitable for production", and that Qwen3-30B-A3B-Instruct is "a reasonable minimum" for local extraction](https://github.com/HKUDS/LightRAG). It also warns that models [below about 50 tokens per second may time out, and that local Qwen models can fall into output loops](https://github.com/HKUDS/LightRAG).
- Letta's README says [the V1 API server is retired and active projects should use letta-code](https://github.com/letta-ai/letta), so old "Letta server plus Python client" guides are out of date.
- MemOS self-hosting needs [Neo4j and Qdrant, while its local plugin uses SQLite with FTS5 and vector search](https://github.com/MemTensor/MemOS).
- MemPalace [gathered over 47,000 stars in two weeks](https://arxiv.org/pdf/2604.21284), and an audit attributes its headline result to verbatim storage rather than its structure **[academic, small independent group]**.

### Inferences
- Rina's use case and the most-starred tools rarely overlap. Graphify, GitNexus and similar tools map code with deterministic parsers. That is useful later if Rina helps with repositories, but it does nothing for "what did I play yesterday".
- The heaviest dependencies fail Rina's constraints on sight: Neo4j or Qdrant self-hosting (MemOS), Postgres and Redis (Memobase), a hosted service (Zep), and a TypeScript harness (Letta).
- The realistic candidates are Graphiti with `falkordblite`, Cognee's embedded stack, and borrowing patterns from Memobase (profile plus events) and MemPalace (keep verbatim text).
- Memobase looks closest conceptually, but nine and a half months without a push makes it a design reference, not a dependency.
- Rina already uses Python and FastAPI, so a TypeScript or Go memory service would add a runtime for little gain.

### Gaps
- I found no independent measurement of idle RAM for any of these stacks.
- Zep Community Edition's current status was not verified; the repository now appears centred on the hosted product.
- supermemory, memU, EverOS and TencentDB Agent Memory were checked for activity only.

## What does it cost per stored message on an 8B model, and do small models and Spanish or Japanese degrade it?

### Takeaway
Graph extraction costs several LLM calls per message and has the weakest evidence on small models. The only controlled test using an 8B model found the graph advantage nearly vanishes, and that extraction recall can collapse. Event facts from Rina's own telemetry need zero LLM calls, which removes most of the problem. No benchmark covers Spanish or Japanese.

### Cited Findings

Pipeline cost:
- Graphiti's `add_episode` path [runs `extract_nodes`, `resolve_extracted_nodes`, edge extraction and resolution, then `extract_attributes_from_nodes`](https://github.com/getzep/graphiti/blob/main/graphiti_core/graphiti.py). The [edge code has separate prompts for extraction, timestamps, attributes and duplicate or contradiction resolution](https://github.com/getzep/graphiti/blob/main/graphiti_core/utils/maintenance/edge_operations.py).
- A third-party guide described [2 to 3 extraction calls and 1 to 2 deduplication calls per episode](https://mintlify.com/getzep/graphiti/advanced/performance-tuning). I only saw this as a search excerpt; the page now returns HTTP 410, so treat it as unconfirmed.
- Mem0 v3 [collapses add into a single LLM call that only adds, then embeds, deduplicates by MD5 and inserts](https://docs.mem0.ai/migration/oss-v2-to-v3) **[vendor]**. Its optional entity features use [spaCy's `en_core_web_sm`](https://github.com/mem0ai/mem0), an English pipeline.
- A KTH-affiliated comparison on 19 LoCoMo sessions measured [Graphiti at 4,948.5k tokens and 180.32 minutes for loading, against 1,017.4k tokens and 24.33 minutes for Mem0](https://arxiv.org/html/2601.07978v1), both on hosted OpenAI **[academic]**. That paper's prose contradicts its token table, and its cost column is implausible (Graphiti cheaper despite about 5 times the tokens), so only the rough ratio is safe to use.
- The ACL 2026 paper reports [extraction time for LongMemEval-S of 156 minutes flat vs 1,181 graph, for LongMemEval-M 452 vs 1,781, for HaluMem 308 vs 673](https://arxiv.org/pdf/2601.01280), with gpt-4o-mini and 16 workers. Retrieval latency was [45 vs 44 ms, 240 vs 574 ms and 15 vs 93 ms](https://arxiv.org/pdf/2601.01280) in the same order.
- A 2026 multi-system study reports that [Zep and Cognee only passed 84 normalized utility after 155.1 s and 116.5 s of amortized construction and query time per query, against 3.67 s for LightMem at 48.3 utility](https://arxiv.org/html/2606.24775v1). MemTensor co-authored this paper and MemOS was among the systems tested.

VRAM and unloading:
- A hosting provider's guide gives [Llama 3.1 8B Q4_K_M at about 5 to 6 GB with 2K context, 6 to 7 GB at 8K and 9 to 10 GB at 32K, and four parallel 2K requests at about 6 to 7 GB](https://www.hostinger.com/tutorials/ollama-gpu-requirements/) (third-party figures, not measured on AMD hardware).
- Ollama [keeps a model loaded for 5 minutes after the last request by default](https://www.ssdnodes.com/learn/ollama-keep-model-loaded) (secondary).
- Graphiti [defaults `SEMAPHORE_LIMIT` to 10 concurrent operations, and its local client defaults to a 16K max output token limit](https://github.com/getzep/graphiti).
- For embeddings, [bge-m3 is 560M parameters](https://huggingface.co/BAAI/bge-m3/discussions/60). A secondary guide lists [about a 1.2 GB Ollama download for bge-m3 and 274 MB for nomic-embed-text](https://www.morphllm.com/ollama-embedding-models) (search excerpt only; the page returned HTTP 429 when fetched). [EmbeddingGemma is 308M parameters, trained in over 100 languages, and Google claims under 200 MB of RAM when quantized](https://ai.google.dev/gemma/docs/embeddinggemma) **[vendor]**.

Small-model reliability:
- The closest evidence is ["Does Memory Need Graphs?" (ACL 2026)](https://aclanthology.org/2026.acl-long.1232/), which used [Llama 3.1 8B for both extraction and answering](https://arxiv.org/pdf/2601.01280). I read these numbers directly from Tables 7 and 8 of the paper:

| Setup | Index | LongMemEval-S accuracy, V=session | LongMemEval-S accuracy, V=key | Recall@5 |
|---|---|---|---|---|
| Llama 3.1 8B | flat | 0.614 | 0.570 | 0.9045 |
| Llama 3.1 8B | graph | 0.620 | 0.518 | 0.9356 |
| gpt-4o-mini, gpt-4o | flat | 0.760 | 0.752 | 0.9284 |
| gpt-4o-mini, gpt-4o | graph | 0.892 | 0.690 | 0.9690 |

- On HaluMem with the same 8B model, [memory extraction recall was 0.8057 flat vs 0.4742 graph, and correct QA was 0.5861 vs 0.4935](https://arxiv.org/pdf/2601.01280). The authors note a granularity mismatch may contribute, and state that [graph construction "requires stronger model capabilities"](https://arxiv.org/pdf/2601.01280). A case study also found [temporal metadata from the graph index distracted Llama 3.1 8B into wrong answers](https://arxiv.org/pdf/2601.01280).
- "Anatomy of Agentic Memory" found [format errors rising from 1.20% to 4.82% (SimpleMem) and from 17.91% to 30.38% (Nemori) moving from gpt-4o-mini to Qwen-2.5-3B, and calls this "Silent Failure"](https://arxiv.org/html/2602.19320v1). It says graph systems are more fragile, but does not quantify that for graph systems specifically.
- A Graphiti contributor measured [`gemma3:12b` on Ollama leaving `valid_at` null on 10 of 40 edges because the grammar treated optional keys as skippable, finding 28 of 45 gold facts before fixes and 37 after](https://github.com/getzep/graphiti/issues/1909) **[contributor]**. The same report says [small models lose edges through exact-name matching (6 of 10 on one episode with `phi4:14b`), and that a state change on a differently named subject is never retired](https://github.com/getzep/graphiti/issues/1909).
- Other Graphiti reports: [silent episode loss when extraction overflows `max_tokens`, with a local model](https://github.com/getzep/graphiti/issues/1707), [a long-open Ollama minimal-example failure, explained by `json_object` mode making models echo the schema](https://github.com/getzep/graphiti/issues/868), and [a fully local Ollama REST server proposal closed by its author because "local models did not reach the extraction quality we needed"](https://github.com/getzep/graphiti/issues/1920). That last comment is from a contributor, is signed as AI-written, and gives no numbers, so it is weak evidence.
- A hands-on Cognee test on a parts-list PDF reported [every model from 14B to 30B failing on structured output, and a 120B model not finishing in over 2 hours on a consumer GPU](https://www.glukhov.org/post/2025/12/selfhosting-cognee-quickstart-llms-comparison/) **[individual, undated, older Cognee version, tabular document task]**. This conflicts with Cognee's own [llama3.1:8b recommendation](https://docs.cognee.ai/guides/local-ollama).

Spanish and Japanese:
- Graphiti appends [an instruction to return extracted information in the source language, with "Otherwise, output English"](https://github.com/getzep/graphiti/blob/main/graphiti_core/llm_client/client.py).
- Mem0's prompts [tell the model to record facts in the input language, with an explicit Japanese example](https://github.com/mem0ai/mem0/blob/main/mem0/configs/prompts.py).
- LightRAG exposes a [`SUMMARY_LANGUAGE` setting](https://github.com/HKUDS/LightRAG).
- SQLite's [trigram tokenizer does not match substrings shorter than 3 characters](https://www.sqlite.org/fts5.html), and [unicode61 only splits on separators](https://www.sqlite.org/fts5.html), so unsegmented Japanese is effectively one long token (the second part is my reading of the docs).
- **[tested here]** With `tokenize="trigram remove_diacritics 1"`, `"pelicula"` matched "película" and `"東京で"` matched, but `"東京"` and `"映画"` returned nothing. `LIKE '%東京%'` did match.
- [`lindera-sqlite` provides a CJK FTS5 tokenizer with IPADIC or UniDic, as a native extension](https://docs.rs/crate/lindera-sqlite/latest/source/README.md).

### Inferences

Estimated cost on Rina's hardware. These are my own rough numbers, not measurements, and assume about 40 to 60 tokens per second output, 1 to 3K tokens prompt per call, and 100 to 500 tokens output. They should be measured with `ollama run --verbose` before relying on them.

| Approach | LLM calls | Rough time per stored item | Notes |
|---|---|---|---|
| Rina telemetry event | 0 | Milliseconds | Game sessions and command runs come from process data, not text |
| Rina session summary plus fact extraction | 1 to 2 per session, not per message | 10 to 40 s after the session ends | Runs once, in the background |
| Mem0 v3 OSS | 1 per add, plus embedding | 5 to 15 s | ADD-only, so no invalidation |
| Graphiti | About 4 at minimum; more as edges increase | 1 to 3 minutes, likely longer for rich messages | Prompt sizes and retries may push this higher |
| LightRAG | Per chunk, plus keyword and answer calls at query time | Unknown | Designed for documents; its own floor is a 30B model |
| Cognee with LLM | Multi-stage; not counted | Unknown | Keyless GLiNER avoids this but quality is unmeasured |

- Per-message extraction clashes with "unloaded after idle". Any store-per-message design keeps the model hot or forces reloads, which could also compete with a game on the same GPU. Extraction should run at session end, and only when no game holds the GPU.
- On 10 GB, `num_ctx` around 8K leaves room for an embedding model; 32K does not. Concurrency must be 1, so Graphiti's defaults need lowering.
- Wolff and Bennati's ratio suggests a very large amplification. LoCoMo conversations [average about 20k tokens over 35 sessions](https://arxiv.org/html/2602.19320v1), so 19 sessions may be around 11k tokens, giving roughly 450 tokens processed per token stored for Graphiti and 90 for Mem0. This is a rough estimate.
- The event facts in Rina's brief are the worst case for extraction and the best case for SQL, because they already exist as structured data. Passing them through an LLM would only add errors.
- For language, nothing suggests graph systems are better or worse specifically in Japanese. The risk is that entity deduplication depends on exact or near-exact names, which should be harder across "Age of Empires II", "AoE2" and "エイジ・オブ・エンパイア2". This needs testing.

### Gaps
- I found no benchmark of any memory system in Spanish or Japanese, and no end-to-end test of Graphiti or Cognee on Qwen 8B. A search for one found nothing published.
- Ollama performance on AMD GPUs (ROCm or Vulkan) was not checked. It will shift the time estimates.
- Exact Graphiti call counts vary per episode and were read from code paths, not traced in a run.
- Cold-load times for 8B models: I found only illustrative figures, no controlled measurement.
- GLiNER quality for Spanish and Japanese in Cognee's configuration was not established.

## What evidence shows graph memory beats simpler retrieval, and which results are disputed?

### Takeaway
There is no clean win. Graphs often improve retrieval recall and multi-session questions with strong extraction models, but controlled studies find the advantage shrinks or reverses with weaker models or on single-fact recall. Most headline scores are vendor-run, not comparable, and from benchmarks that may not need memory at all.

### Cited Findings

Vendor-run or disputed:
- Zep's paper reports [94.8% vs 93.4% for MemGPT on DMR, and up to 18.5% better on LongMemEval](https://arxiv.org/abs/2501.13956) **[vendor]**.
- Zep's 84% LoCoMo claim was challenged by Mem0's CTO, who [re-ran it and reported 58.44%; Zep acknowledged a calculation error, revised to 75.14% and rejected the 58.44% figure. The issue was closed for inactivity, unresolved](https://github.com/getzep/zep-papers/issues/5). Both are interested parties.
- Zep in turn [alleges implementation errors in Mem0's Zep evaluation and argues LoCoMo itself is weak, with an unusable Category 5](https://blog.getzep.com/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/) **[vendor]**.
- Mem0 reports [92.5 on LoCoMo, 94.4 on LongMemEval, 64.1 on BEAM 1M and 48.6 on BEAM 10M at a top-200 retrieval budget, from its managed platform with "proprietary optimizations not available in the open-source SDK"](https://github.com/mem0ai/mem0) **[vendor]**. So these are not results for what Rina could run. An [arXiv paper reports practitioners failing to reproduce Mem0's LOCOMO numbers locally](https://arxiv.org/pdf/2604.10981) (I saw this only as a search excerpt).
- MemOS claims [88.83 on LoCoMo and 89.20 on LongMemEval](https://github.com/MemTensor/MemOS) **[vendor]**.
- Cognee's [BEAM 100K score of 0.79 uses four rounds over 20 questions from one conversation, with benchmark-specific prompts and formatting](https://github.com/topoteretes/cognee) **[vendor, and it discloses this]**.
- MemPalace's [100% LoCoMo used top_k=50, effectively retrieving everything; realistic figures are 60.3% Recall@10 raw and 88.9% hybrid; 96.6% LongMemEval is attributable to verbatim text with MiniLM embeddings](https://arxiv.org/pdf/2604.21284) **[academic audit]**. MemPalace's [README now lists the 60.3 and 88.9 figures](https://github.com/MemPalace/mempalace).
- Letta [scored 74.0% on LoCoMo using plain file tools with GPT-4o mini, against Mem0's self-reported 68.5% for its best graph variant](https://www.letta.com/blog/benchmarking-ai-agent-memory) **[vendor, unmatched conditions]**. It concludes that knowing when and how to search matters more than the store.

Independent or more controlled:
- ["Does Memory Need Graphs?"](https://aclanthology.org/2026.acl-long.1232/) concludes [foundational settings have a substantial impact, and that graphs can help in some configurations while poor construction or retrieval can degrade results](https://arxiv.org/pdf/2601.01280). With strong models, [graph reached 0.892 vs 0.760 flat when returning whole sessions, but only 0.690 vs 0.752 when returning keys](https://arxiv.org/pdf/2601.01280). FalkorDB, a graph vendor, [quotes the favourable 89% vs 76% and also the 62.0 vs 61.4 small-model result](https://www.falkordb.com/blog/agent-memory-for-long-running-agents/).
- "Selective Forgetting" found [graph RAG worse than a flat baseline on LongMemEval: judge accuracy 0.454 vs 0.536 (difference −0.082, 95% CI −0.128 to −0.034), with 0.607 vs 0.911 on single-session assistant questions and a small gain only on temporal reasoning, 0.293 vs 0.278](https://arxiv.org/html/2608.28978v1). The authors themselves build graph memory, so this goes against their interest. They caution it covers [one pipeline and one benchmark, run once](https://arxiv.org/html/2608.28978v1).
- Wolff and Bennati found [Graphiti at 11.1% vs Mem0 at 7.5%, p = 0.2269, not significant](https://arxiv.org/html/2601.07978v1), with about two-thirds of answers being "I don't know", which limits what this shows.
- "Are We Ready?" concludes [no architecture dominates, retaining original conversation matters more than added abstraction, and raw long-context retrieval still beat most memory systems on time-dependent queries](https://arxiv.org/html/2606.24775v1). The summary also noted an [internal contradiction about graphs and temporal reasoning](https://arxiv.org/html/2606.24775v1), and a vendor co-authored it.
- StructMemEval found [graph variants inconsistent (EMem-G 0.26 vs EMem 0.25; Mem0-G 0.22 vs Mem0 0.30), a file-based agent at 0.55, and count-based accounting near zero for all systems](https://arxiv.org/html/2602.11243v3).

Critiques of the benchmarks:
- "Anatomy of Agentic Memory" notes [LoCoMo averages about 20k tokens, which fits in a modern context window, and only LongMemEval-M exceeds 1M tokens and truly requires external memory](https://arxiv.org/html/2602.19320v1).
- Scores [mix retrieval recall with end-to-end QA across papers, so they are not comparable](https://preuve.ai/blog/ai-memory-systems-statistics-2026) (secondary roundup, consistent with the MemPalace audit).

### Inferences
- The most decision-relevant row is the 8B one: 0.620 vs 0.614 is effectively a tie, while construction was several times more expensive in the same paper's cost table (measured with gpt-4o-mini, so the local multiple could differ).
- Three of Rina's needs map onto question types where graphs did not clearly help: preference and single-fact recall, knowledge updates, and counting. Time totals like "2h 13m" are answered exactly by SQL, and StructMemEval suggests memory systems fail at this.
- Retrieval recall gains are real (0.9356 vs 0.9045 at 8B), but they did not translate into better answers. At Rina's scale, a short list of candidates plus raw session text is likely to do as well.
- Benchmarks use English synthetic or crowd-sourced conversations at volumes far above what one person will generate in months, so a personal test set matters more than any published score.

### Gaps
- No independent reproduction settled the Zep vs Mem0 dispute.
- No study tests a telemetry-backed event table against graph memory, since benchmarks assume everything arrives as conversation text.
- I read "Are We Ready?", "Anatomy", "Selective Forgetting" and StructMemEval through a summarizing fetch, and the final part of three of them was not read. Recheck those numbers against the papers before formal citation. The "Does Memory Need Graphs?" tables and the MemPalace audit figures were read directly from the PDF text.
- The ATANT reproduction claim and the Zep blog critique were seen only as search excerpts.

## What matters for temporal facts, and how can it be done simply with SQL?

### Takeaway
What matters is separating when something was true from when Rina learned it, retiring old values instead of overwriting them, and resolving "yesterday" against a local date. All of this fits in ordinary columns, and with a controlled vocabulary a unique index can enforce it without an LLM judging contradictions.

### Cited Findings
- Graphiti stores [facts as triplets with temporal validity windows, tracking what is true now and what was true before](https://github.com/getzep/graphiti), and has [dedicated temporal invalidation and contradiction resolution code](https://github.com/getzep/graphiti/blob/main/graphiti_core/utils/maintenance/edge_operations.py). This is the strongest temporal model among the projects reviewed.
- Its reliability depends on extraction: [dates were missing on small models, and contradictions are only checked between the same entity pair](https://github.com/getzep/graphiti/issues/1909) **[contributor]**. Deletion is delicate too, as shown by a [bug where `remove_episode` deleted restated facts and left the removed content in summaries and invalidations](https://github.com/getzep/graphiti/issues/2034) (since closed).
- Mem0 OSS v3 has no dedicated mechanism: [the new fact is stored alongside the old one, and ranking is expected to surface the current one](https://docs.mem0.ai/migration/oss-v2-to-v3).
- In the "Selective Forgetting" study, [knowledge-update F1 was 0.456 graph vs 0.511 flat, attributed to a conflict-resolution policy keeping stale values](https://arxiv.org/html/2608.28978v1). Graph structure alone does not fix staleness.
- MemPalace shows the pattern can live in SQLite: [a temporal entity-relationship graph with validity windows and add, query, invalidate and timeline operations](https://github.com/MemPalace/mempalace).
- Memobase [records user events separately from profiles, for time-related questions](https://github.com/memodb-io/memobase) **[vendor]**. This is the same split proposed for Rina.
- **[tested here]** A partial unique index rejected a second current value for the same subject and predicate. Retiring and inserting in one transaction worked. An as-of query returned the old value for a past date and the new value for now. Retired facts disappeared from the search index through a trigger.

### Inferences
- Four timestamps are enough: `valid_from` and `valid_to` for real-world validity, `recorded_at` and `retired_at` for Rina's knowledge. Retired rows keep history, while hard deletion remains available when the user asks.
- A closed predicate list (around 20 to 30 values such as `editor_favorito` or `juego_actual`) makes single-value conflicts a key lookup. This is much easier on an 8B model than asking it to judge free-form contradictions, and it avoids the "different subject" gap found in Graphiti.
- Store `local_date` on events at write time. This stops "yesterday" drifting with UTC or travel. Resolve "ayer", "anteayer", "昨日", "おととい", "先週" and similar with a small Python date parser rather than the LLM, then pass exact dates to SQL.
- Model the assistant's output so it quotes retrieved values, for example an exact "2h 13m" from SQL, rather than recomputing durations. Since the 8B model can be [distracted by temporal metadata](https://arxiv.org/pdf/2601.01280), retrieved context should stay short and direct.

### Gaps
- No study was found comparing bi-temporal columns with graph edges on the same data. The recommendation rests on the requirements and the tests above, not on a head-to-head benchmark.

## Recommendation: is structured SQLite enough, what triggers a graph, and which project would be chosen?

### Takeaway
Yes. Start with structured SQLite: events, facts, preferences, summaries, raw messages, FTS5, and optional vectors. Add a graph only when a personal test set shows real relational failures and the extraction model has proven itself. If that happens, first try graph tables in SQLite, then Graphiti with `falkordblite`.

### Cited Findings
- Retaining raw content has support: ["retaining original conversational content matters more than adding abstraction"](https://arxiv.org/html/2606.24775v1), and the MemPalace audit found [verbatim retrieval at 96.6% vs 84.2% for its lossy compression](https://arxiv.org/pdf/2604.21284). ACL's strong-baseline advice is to [keep the session as a key when allowed](https://arxiv.org/pdf/2601.01280).
- Separately indexed derived data has support: [flat keys of summaries, facts and keywords are a strong baseline, and "session,[S,F,K]" performs well](https://arxiv.org/pdf/2601.01280).
- Popular local-first tools already work this way: [Engram uses SQLite with FTS5](https://github.com/Gentleman-Programming/engram) and [claude-mem uses SQLite and FTS5 plus Chroma](https://github.com/thedotmack/claude-mem).
- One hands-on account of a personal agent [replaced a vector database with Markdown, FTS5 and grep, for under 1,000 documents](https://news.mewayz.com/news/182804/Technology/March-25-2026/Why-I-Replaced-My-AI-Agents-Vector-Database-With-grep) (one anecdote, low weight).
- Temporal or graph organization [helps mainly with cross-session aggregation on LongMemEval](https://arxiv.org/html/2606.24775v1), and graph construction [needs stronger extraction models](https://arxiv.org/pdf/2601.01280).
- `sqlite-vec` works but is [pre-1.0, with its last commit in May 2026](https://github.com/asg017/sqlite-vec), so it should sit behind a small interface and stay optional.
- For multilingual embeddings, [EmbeddingGemma](https://ai.google.dev/gemma/docs/embeddinggemma) and [bge-m3](https://www.morphllm.com/ollama-embedding-models) cover many languages, while base nomic-embed-text is described as [mainly suited to English](https://www.morphllm.com/ollama-embedding-models) (secondary, search excerpt only). No Japanese or Spanish comparison was found.

### Inferences

Recommended retrieval order (my design, based on the evidence above):
1. **Events by SQL.** Time and quantity questions become `query_events(kind, name, from, to, aggregate)`, a tool call with dates resolved in Python. No embeddings or graph are involved.
2. **Current preferences and facts.** Inject a short block of explicit preferences and relevant current facts.
3. **Text search.** FTS5 over facts and summaries, with `LIKE` as a fallback for queries under three characters. Then raw messages for the matching session.
4. **Vectors, only if needed.** Add them when the test set shows paraphrase misses. Merge with reciprocal rank fusion. Under about 50k items, BLOBs with numpy may be enough and avoid a native dependency.

Write path:
- Telemetry writes events directly.
- At session end, one or two LLM calls produce a summary and candidate facts using Ollama's `json_schema` mode, with [every property marked as required](https://github.com/getzep/graphiti/issues/1909), `num_ctx` around 8K and one request at a time.
- Validate against the predicate list and mark results as `inferred`, visible and deletable in the UI. Explicit "recuerda que..." requests are written immediately as `explicit`.
- Deletion must be real: remove from the table, FTS and vectors, and mark derived summaries as stale so deleted content does not persist in them. Graphiti's [deletion bug](https://github.com/getzep/graphiti/issues/2034) shows why this should be tested.

Build a test set before making any architecture change: about 50 to 100 real questions split across Spanish, Japanese and mixed, with expected answers. Include preference, update, temporal, counting and relational questions. Rerun it on each memory change.

Concrete trigger for a graph (thresholds are my judgement). Require **A and B**, sustained over two evaluations at least a month apart:
- **A, need (either):**
  - At least 20% of test-set failures come from relational multi-hop questions, such as "which projects used the library that broke the build Sebas fixed last week?", where the needed items exist but a two-step SQL or FTS lookup cannot connect them.
  - More than about 5,000 linked entities, or hand-written recursive queries have become a recurring maintenance burden.
- **B, extraction capability (all):**
  - The extraction model reaches at least 0.8 F1 for entities and relations on a hand-labelled sample of about 100 Rina messages in **both** Spanish and Japanese, and resolves aliases such as "AoE2" and "Age of Empires II".
  - A background run completes without interfering with interactive use or games.

Not valid triggers: GitHub popularity, vendor benchmark scores, a nice-looking visualization, or wanting per-project memory. A `project` column handles per-project scoping.

Adoption path if the trigger fires:
- **Step 1, graph inside SQLite.** Add `entities`, `entity_aliases` and `relations` with validity columns, queried by recursive CTEs. This keeps a single database file and handles one- or two-hop needs. GraphQLite is an option only if Cypher becomes necessary, though it is pre-1.0.
- **Step 2, single project: Graphiti with `falkordblite`.** It has the strongest temporal model, is Python-native, is actively developed, and Apache-2.0. Run it on a **stronger or scheduled extraction model, not the chat 8B model**, keep SQLite as the source of truth for events and preferences, and feed Graphiti only conversational text. Main risks: `falkordblite` has very little adoption (62 stars), FalkorDB's core is SSPL (fine for personal use), and local-model failures need the `json_schema` and required-keys fixes plus monitoring for [silently dropped episodes](https://github.com/getzep/graphiti/issues/1707).
- **Runner-up: Cognee**, if "no separate server process, ever" outranks temporal accuracy. Its embedded stack is the simplest, and its docs [recommend an 8B model for structured extraction](https://docs.cognee.ai/guides/local-ollama) **[vendor]**, while Graphiti's README only uses [`deepseek-r1:7b` as a configuration example](https://github.com/getzep/graphiti). I did not verify its temporal or deletion behaviour in depth, and the [one hands-on report found is negative](https://www.glukhov.org/post/2025/12/selfhosting-cognee-quickstart-llms-comparison/).
- **Not recommended for Rina:** Mem0 OSS for graph (removed) or for temporal updates (ADD-only); LightRAG (documents, and a 30B floor that likely exceeds a 10 GB budget); Letta (now a TypeScript harness); MemOS self-host (Neo4j and Qdrant); Memobase (stale, Postgres and Redis); Kuzu directly (archived).

Confidence: high that a graph should not be the starting point, since the requirements, the 8B evidence and the telemetry argument all agree. Medium on Graphiti as the later pick, because no one has published a test matching Rina's hardware and languages, and the landscape is changing quickly.

### Gaps
- The trigger thresholds are judgement calls, not empirically derived values.
- Whether the 8B model reliably makes the `query_events` tool call in Spanish and Japanese has not been tested. A keyword and date pre-router may be needed.
- Whether a 12B to 14B extraction model fits alongside other GPU use on this PC was not evaluated.

## Concrete minimal schema

### Takeaway
Six tables plus one FTS index cover preferences, validity-dated facts, events and viewable, deletable summaries, while retaining raw messages. I ran this DDL and the queries below in-memory on SQLite 3.54.0, and all behaved as described. Trigram `remove_diacritics` requires a recent SQLite, so check the version Python links against.

### Cited Findings
- FTS5 options and the [3-character trigram limit](https://www.sqlite.org/fts5.html) are as documented.
- **[tested here]** Results: SUM over events returned 2 h 13 min for the Age of Empires II example, and the last failed build returned 40 minutes. The partial unique index rejected a duplicate current fact, and the as-of query returned the correct historical value. Spanish without the accent matched, 3-character Japanese matched, 2-character Japanese needed `LIKE`, deleting a source message marked its summary stale, and deleting a summary removed it from FTS.

### Inferences

```sql
PRAGMA foreign_keys = ON;   -- set per connection
PRAGMA journal_mode = WAL;

-- Raw conversation: the source of truth for anything derived.
CREATE TABLE messages (
  id          INTEGER PRIMARY KEY,
  session_id  TEXT NOT NULL,
  role        TEXT NOT NULL CHECK (role IN ('user','assistant','tool')),
  lang        TEXT,                 -- 'es', 'ja'
  text        TEXT NOT NULL,
  created_at  TEXT NOT NULL         -- ISO 8601 UTC
);

-- Current settings and tastes. The user can view, edit and delete these.
CREATE TABLE preferences (
  key               TEXT PRIMARY KEY,   -- 'idioma_respuesta', 'nombre_preferido'
  value             TEXT NOT NULL,
  origin            TEXT NOT NULL CHECK (origin IN ('explicit','inferred')),
  source_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
  updated_at        TEXT NOT NULL
);

-- Statements that can change, with two time axes.
CREATE TABLE facts (
  id                INTEGER PRIMARY KEY,
  subject           TEXT NOT NULL,      -- canonical name: 'Sebas', 'rina'
  predicate         TEXT NOT NULL,      -- closed list validated in Python
  value             TEXT NOT NULL,
  single_valued     INTEGER NOT NULL DEFAULT 1,
  valid_from        TEXT,               -- when it became true
  valid_to          TEXT,               -- when it stopped being true
  recorded_at       TEXT NOT NULL,      -- when Rina learned it
  retired_at        TEXT,               -- when Rina stopped treating it as current
  superseded_by     INTEGER REFERENCES facts(id) ON DELETE SET NULL,
  source_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX facts_one_current ON facts(subject, predicate)
  WHERE single_valued = 1 AND retired_at IS NULL AND valid_to IS NULL;
CREATE INDEX facts_lookup ON facts(subject, predicate, valid_from);

-- Things that happened. Written by telemetry where possible, without an LLM.
CREATE TABLE events (
  id          INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL,          -- 'game_session', 'command_run', 'build'
  name        TEXT NOT NULL,          -- 'Age of Empires II', 'cargo build'
  project     TEXT,
  started_at  TEXT NOT NULL,          -- ISO 8601 UTC
  ended_at    TEXT,
  local_date  TEXT NOT NULL,          -- user's calendar day, fixed at write time
  duration_s  INTEGER GENERATED ALWAYS AS
              (CAST(round((julianday(ended_at) - julianday(started_at)) * 86400) AS INTEGER)) VIRTUAL,
  outcome     TEXT,                   -- 'ok', 'failed', 'cancelled'
  exit_code   INTEGER,
  source      TEXT NOT NULL CHECK (source IN ('telemetry','user_said')),
  attrs       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(attrs))
);
CREATE INDEX events_by_day  ON events(local_date, kind);
CREATE INDEX events_by_name ON events(kind, name, started_at);

-- Automatic summaries, viewable and deletable.
CREATE TABLE summaries (
  id          INTEGER PRIMARY KEY,
  scope       TEXT NOT NULL CHECK (scope IN ('session','day','week','project')),
  scope_key   TEXT NOT NULL,          -- session id, '2026-10-30', 'rina'
  text        TEXT NOT NULL,
  model       TEXT,
  stale       INTEGER NOT NULL DEFAULT 0,  -- a source was deleted: regenerate or hide
  created_at  TEXT NOT NULL
);
CREATE TABLE summary_sources (
  summary_id INTEGER NOT NULL REFERENCES summaries(id) ON DELETE CASCADE,
  message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  PRIMARY KEY (summary_id, message_id)
);
CREATE TRIGGER summary_source_gone AFTER DELETE ON summary_sources BEGIN
  UPDATE summaries SET stale = 1 WHERE id = old.summary_id;
END;

-- Shared search index. Trigram handles Japanese without native extensions.
CREATE VIRTUAL TABLE memory_fts USING fts5(
  text, doc_type UNINDEXED, doc_id UNINDEXED,
  tokenize = "trigram remove_diacritics 1"
);
CREATE TRIGGER facts_ai AFTER INSERT ON facts WHEN new.retired_at IS NULL BEGIN
  INSERT INTO memory_fts(text, doc_type, doc_id)
  VALUES (new.subject || ' ' || new.predicate || ' ' || new.value, 'fact', new.id);
END;
CREATE TRIGGER facts_au AFTER UPDATE OF retired_at ON facts WHEN new.retired_at IS NOT NULL BEGIN
  DELETE FROM memory_fts WHERE doc_type = 'fact' AND doc_id = new.id;
END;
CREATE TRIGGER facts_ad AFTER DELETE ON facts BEGIN
  DELETE FROM memory_fts WHERE doc_type = 'fact' AND doc_id = old.id;
END;
CREATE TRIGGER summaries_ai AFTER INSERT ON summaries BEGIN
  INSERT INTO memory_fts(text, doc_type, doc_id) VALUES (new.text, 'summary', new.id);
END;
CREATE TRIGGER summaries_ad AFTER DELETE ON summaries BEGIN
  DELETE FROM memory_fts WHERE doc_type = 'summary' AND doc_id = old.id;
END;
```

Example queries:

```sql
-- "How long did I play Age of Empires II yesterday?" (date resolved in Python)
SELECT SUM(duration_s) FROM events
WHERE kind = 'game_session' AND name LIKE '%Age of Empires%' AND local_date = :yesterday;

-- "That build that failed": most recent failure, with its duration
SELECT name, duration_s / 60 AS minutes, outcome FROM events
WHERE kind = 'command_run' AND outcome = 'failed'
ORDER BY started_at DESC LIMIT 1;

-- Current value of a fact
SELECT value FROM facts
WHERE subject = :s AND predicate = :p AND retired_at IS NULL AND valid_to IS NULL;

-- What was true on a past date (assumes valid_from is known)
SELECT value FROM facts
WHERE subject = :s AND predicate = :p
  AND valid_from <= :d AND (valid_to IS NULL OR valid_to > :d);

-- Replacing a fact, inside one transaction:
-- 1. UPDATE the old row: set valid_to and retired_at.
-- 2. INSERT the new row.
-- 3. UPDATE the old row: set superseded_by to the new id.
```

Implementation notes:
- Quote each user term for FTS5 (`"東京で"`) so punctuation cannot break the query. Route terms under 3 characters to `LIKE '%…%'`, which is acceptable at personal scale. If Japanese search misses become common, tokenize in Python or adopt `lindera-sqlite`, and keep the table shape unchanged.
- A game alias table can come later, so that "AoE2" resolves to the canonical `name` in `events`.
- If vectors are added, use one table keyed by (`doc_type`, `doc_id`) and extend the same delete triggers or application deletion path.
- BM25 scores from a very small corpus are nearly meaningless (**[tested here]**, one row scored about −1e−6), so ranking cannot be evaluated until there is real data.
- Deleting a fact does not rewrite its source message or summary. The "delete" action in the UI should offer to delete the source too, or re-extraction can bring the fact back.

### Gaps
- The schema was tested for correctness on a handful of rows, not for ranking quality or scale.
- The predicate list and the `name` canonicalization rules are not designed yet.
