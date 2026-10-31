# Local LLMs for a Japanese-speaking character assistant ("Rina") on an RX 9070 XT, as of 31 October 2026

Source quality labels used on every citation:
- **[A]** primary: model card, project page, official docs, GitHub issue with maintainer activity or reproducible report.
- **[B]** named secondary with a stated method: Classmethod hands-on, Qualiteg's Nejumi snapshot, llama.cpp community benchmark threads, dated personal benchmark with method.
- **[C]** individual anecdote or small informal test (note.com, Hatena). Useful for character work, not generalisable.
- **[D]** low confidence: SEO, aggregator or auto-generated style pages. Used only where nothing better exists, and flagged.

Budget used throughout: 16 GB minus 4.2 to 4.4 GB desktop leaves about 11.6 GB free. Target is 10 GB or less including context.

## Which models fit the budget and are strongest in Japanese today?

### Takeaway
No model dominates all axes. Within budget, Gemma 4 E4B has the best published roleplay and writing scores, Qwen3.5-9B has the best overall Nejumi and reasoning scores but weak roleplay, and Gemma 4 12B QAT is the most promising untested-by-leaderboards option. Qwen3.8 exists but has no 8B: this confirms the earlier search on size, and only the 27B and 2.4T sizes are published.

### Cited Findings

**Qwen 3.x sizes (confirm or refute)**
- Qwen3.8 lists only `Qwen/Qwen3.8-2.4T-A95B` (2026-08-12) and `Qwen/Qwen3.8-27B` (2026-08-14). The only small sizes on that page (9B, 4B, 2B, 0.8B) belong to Qwen3.5 — [A: QwenLM/Qwen3.8](https://github.com/QwenLM/Qwen3.8).
- Ollama's `qwen3.8` has 13 tags, all `latest` or `27b`, the smallest at 18 GB. No tag is below 27B — [A: Ollama qwen3.8 tags](https://ollama.com/library/qwen3.8/tags).
- Ollama's `qwen3.6` has only 27B and 35B families. The smallest is `qwen3.6:27b-q4_K_M` at 17 GB — [A: Ollama qwen3.6 tags](https://ollama.com/library/qwen3.6/tags). Classmethod says the same: Qwen3.5 stays in the small tier because Qwen3.6 has nothing below 27B — [B: Classmethod, 2026-07-24](https://dev.classmethod.jp/en/articles/local-llm-guide-2026-summer/).
- Qwen3.5 small tags on Ollama: `0.8b`, `2b`, `4b`, `9b`. `qwen3.5:9b-q4_K_M` is 6.6 GB, and `qwen3.5:4b-q4_K_M` is 3.3 GB — [A: Ollama qwen3.5 tags](https://ollama.com/library/qwen3.5/tags).
- Caution: a search summary of Japanese comparison articles listed "Qwen3.5 8B" and "Qwen3.5 14B". Neither appears on the official lists above, so treat these names as errors. I could not attribute them to one specific article.

**Size and naming conflicts, resolved against primary pages**
- Gemma 4 E4B is not a 4B model in practice. Ollama issue metadata reports `gemma4:latest` as 7.5B Q4_K_M — [A: ollama#19044](https://github.com/ollama/ollama/issues/19044), and one blogger notes about 8B — [C: nowokay, 2026-04-03](https://nowokay.hatenablog.com/entry/2026/04/03/181556).
- Gemma 4 12B has about 11.95B total parameters, is dense, and has a 256K context — [A: Google model card](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf).
- File sizes differ by packaging. E4B Q4_K_M is 6.6 GB on Ollama — [A: Ollama gemma4 tags](https://ollama.com/library/gemma4/tags) — and 4.98 GB on Unsloth — [A: unsloth E4B GGUF](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF).
- Gemma 4 12B QAT sizes: 7.2 GB on Ollama — [A](https://ollama.com/library/gemma4/tags); Q4_0 6.98 GB from Google — [A](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf); `UD-Q4_K_XL` 6.72 GB from Unsloth, in search results — [A: unsloth 12B QAT file](https://huggingface.co/unsloth/gemma-4-12B-it-qat-GGUF/blob/main/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf).
- 12B VRAM claims conflict. Unsloth's QAT guide gives a 7 GB memory target (as summarised in search) — [A: Unsloth QAT guide](https://unsloth.ai/docs/models/gemma-4/qat). Classmethod puts it in its 16 GB tier — [B](https://dev.classmethod.jp/en/articles/local-llm-guide-2026-summer/). Hack-Log says 16 GB is the safe line with TTS, explicitly as an estimate — [C: Hack-Log, 2026-06-09](https://note.com/hacklog_stealth/n/nb2ad0725007a).
- The 12B release date is not given on the card. One article mentions June 4th — [C: dkvingway](https://note.com/dkvingway/n/n228b82db4d7b?hl=en). That article is timestamped May 29, so its text was edited later or the date is unreliable. Low confidence.

**Japanese-focused and other options**
- Qwen3 Swallow: 8B, 30B-A3B, 32B. RL v0.2 released 2026-02-20, Apache 2.0. GPTQ builds were withdrawn on 2026-02-23 for repetitive generation — [A: Qwen3 Swallow page](https://swallow-llm.github.io/qwen3-swallow.en.html).
- Qwen3 Swallow has no reasoning toggle and "has not been explicitly trained for Tool Use" — [A: model card](https://huggingface.co/tokyotech-llm/Qwen3-Swallow-8B-RL-v0.2). Listed languages are Japanese and English.
- GPT-OSS Swallow: only 20B and 120B. Official quantised form is MXFP4. Recommended usage is reasoning "medium" — [A: GPT-OSS Swallow page](https://swallow-llm.github.io/gptoss-swallow.en.html). Over budget in practice (see Inferences).
- NVIDIA-Nemotron-Nano-9B-v2-Japanese: released 2026-02-17, Mamba2-Transformer hybrid, JA and EN listed, trained further on Japanese tool-calling data, "ready for commercial use" — [A: model card](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese).
- LLM-jp-4.1 8B thinking: Q4_K_M 5.5 GB, Apache 2.0. The card says running with llama.cpp requires a specific fork because upstream lacks tokenizer fixes and chat parsing will fail — [A: GGUF card](https://huggingface.co/llm-jp/llm-jp-4.1-8b-thinking-gguf).
- LLM-jp-4.1 is tagged EN and JA, and the card says it is "not intended for direct use in production services" — [A: model card](https://huggingface.co/llm-jp/llm-jp-4.1-8b-thinking). Release was 2026-09-28 per a secondary explainer — [D: issoh](https://www.issoh.co.jp/md/tech/11674).
- Awesome-Japanese-LLM lists these 2026 open models under 15B: LLM-jp-4 and 4.1 8B, Qwen3 Swallow 8B, CAT-Thinking-8B, ELYZA-Diffusion-1.0-Dream-7B, ABEJA-Qwen3-14B-Agentic, Nemotron JP, LFM2.5-1.2B-JP and others. It marks Sarashina3 mini and nano and Sakana Namazu as API-only, and RakutenAI-3.0 at 671B. No 2026 PLaMo open model appears, and PLaMo 3 is dated 2025 — [A: awesome-japanese-llm](https://llm-jp.github.io/awesome-japanese-llm/) (first 100,000 characters read of 180,000).
- CAT-Thinking-8B is built on Qwen3-Swallow v0.2 and reasons in Japanese. No official GGUF found — [D: Featherless listing](https://featherless.ai/models/cyberagent/CAT-Thinking-8B). A community GGUF exists for the agent sibling — [C: mradermacher/CAT-Paws-8B-GGUF](https://huggingface.co/mradermacher/CAT-Paws-8B-GGUF).
- Shisa V2.1 Qwen3 8B is a JA and EN chat model with Shaberi v2.1 7.353 and shisa-jp-rp-bench 4.792. Its licence is inconsistent on the page (Apache-2.0 metadata, MIT in the table). Thinking and tools are not mentioned — [A: model card](https://huggingface.co/shisa-ai/shisa-v2.1-qwen3-8b). I could not verify a specific GGUF repo; the card only links a list of 11 quantisations.

**Character-specific evidence for Gemma 4 and Qwen**
- Gemma 4 E4B held a system-prompt persona when asked to change it, while Qwen3.5-9B switched persona. The same author rates Gemma weaker overall but praises its Japanese expression — [C: nowokay, 2026-04-03](https://nowokay.hatenablog.com/entry/2026/04/03/181556).
- E4B suited a light, airy girl character better than 26B, and Thinking off gave smoother character replies. Thinking on sometimes produced awkward Japanese — [C: tane, 2026-04-04](https://note.com/tane3628/n/n084f82be2133?hl=en).
- A conflicting report: E2B and E4B at Q8_0 "cannot stay in character", misread relationships and tone, and E4B's JSON format collapsed. 12B got no clear verdict ("may be unstable"). Thinking state is not stated — [C: dkvingway, 2026-05-29](https://note.com/dkvingway/n/n228b82db4d7b?hl=en).
- In a summarisation test on an RTX 3060 (not conversation), Gemma 4 12B QAT ranked first over Qwen3-14B. The author also says Qwen models sometimes mix in Chinese characters and produce rough Japanese. ELYZA was excluded as too uncooperative with instructions — [C: masa7an, 2026-07-31](https://masa7an.hatenablog.com/entry/2026/07/31/213305).

### Inferences
- Rina's job is roleplay and writing, not reasoning, so Swallow leaderboard roleplay and writing subscores (next section) matter more than the headline averages. Those subscores favour Gemma 4.
- E4B roleplay reports conflict, and the negative one used a harder structured setup (JSON with speech, thoughts and analysis). Rina's JSON output is simpler, but that failure mode must be tested directly.
- GPT-OSS Swallow 20B is excluded: 20B parameters at about 4 bits would exceed 10 GB, the official quantisation is MXFP4 rather than GGUF, and it expects reasoning. I did not confirm a GGUF file size.
- Excluded for fit or runtime: LLM-jp-4.1 (needs a llama.cpp fork, so no plain Ollama path), Qwen3.6 and Qwen3.8 (at least 17 GB), Gemma 4 26B (at least 16 GB), RakutenAI-3.0 (size), Sarashina3 and Namazu (API-only), Sarashina2.2 3B (weak scores below).

### Gaps
- I found no current size listing for PLaMo open weights or a lightweight Sakana open model.
- No hands-on report tested casual plain-form ("タメ口") Japanese specifically on these small models.
- The Japanese-RP-Bench dataset exists — [A: Aratako dataset discussions](https://huggingface.co/datasets/Aratako/Japanese-RP-Bench-testdata-SFW/discussions) — but I found no ranking table.

## What Japanese benchmarks exist and what do they show?

### Takeaway
Swallow Leaderboard v2 and Nejumi 4 are the two usable sources, and they rank small models differently. Nejumi favours Qwen3.5 with reasoning enabled. Swallow's Japanese MT-Bench roleplay and writing columns favour Gemma 4 E4B. Gemma 4 12B, llm-jp-4.1 and Qwen3.6 are absent from the Swallow page.

### Cited Findings

**Swallow Leaderboard v2** (page undated, footer "2025-2026") — [A: Swallow leaderboard](https://swallow-llm.github.io/leaderboard/index-post.ja.html)

| Model | JA avg | EN to JA | JA to EN | M-IFEval (JA) | JA MT-Bench avg | Roleplay | Writing |
|---|---|---|---|---|---|---|---|
| Gemma 4 26B-A4B (over budget, reference) | 0.646 | 0.280 | 0.261 | 0.867 | 0.806 | 0.753 | 0.745 |
| **Gemma 4 E4B** | 0.484 | 0.261 | 0.228 | 0.637 | 0.758 | **0.719** | **0.697** |
| Gemma 4 E2B | 0.431 | 0.256 | 0.227 | 0.646 | 0.726 | 0.673 | 0.692 |
| **Qwen3.5-9B** | 0.534 | 0.174 | 0.209 | 0.518 | 0.707 | 0.538 | 0.594 |
| Qwen3.5-4B | 0.456 | 0.080 | 0.147 | 0.456 | 0.618 | 0.436 | 0.435 |
| **Qwen3-8B** | 0.491 | 0.202 | 0.201 | 0.611 | 0.689 | 0.605 | 0.590 |
| **Qwen3-Swallow-8B-RL-v0.2** | 0.510 | 0.222 | 0.201 | 0.566 | 0.710 | 0.646 | 0.628 |
| Qwen3-Swallow-8B-SFT-v0.2 | 0.449 | 0.228 | 0.199 | 0.549 | 0.687 | 0.680 | 0.610 |
| **Nemotron Nano 9B v2 Japanese** | 0.503 | 0.207 | 0.196 | 0.637 | 0.689 | 0.591 | 0.583 |
| llm-jp-4-8b-thinking | 0.448 | 0.227 | 0.189 | 0.677 | 0.706 | 0.690 | 0.670 |
| Llama 3.1 Swallow 8B v0.5 | 0.341 | 0.249 | 0.222 | 0.496 | 0.565 | 0.601 | 0.605 |
| Sarashina2.2 3B | 0.260 | 0.002 | 0.160 | 0.288 | 0.562 | 0.590 | 0.537 |
| GPT-OSS-Swallow-20B-RL (over budget) | 0.568 | 0.248 | 0.210 | 0.673 | 0.726 | 0.662 | 0.613 |

- Gemma 4 12B, Qwen3.6, Qwen3.8 and llm-jp-4.1 are not on this page. The page does not define the columns or the translation score scale. Use the numbers only for relative comparison.
- **Conflict:** the Swallow project page reports Qwen3 Swallow 8B RL at JA avg 0.557, EN avg 0.694, JA MT-Bench 0.844 — [A: project page](https://swallow-llm.github.io/qwen3-swallow.en.html). Leaderboard v2 shows 0.510, 0.668 and 0.710. Both are official. The likeliest cause is different evaluation versions, which I did not confirm. Do not mix the two.

**Nejumi Leaderboard 4**, snapshot of 2026-10-22, reported by Qualiteg. Scores combine 35 columns across general performance and alignment — [B: Qualiteg](https://journal.qualiteg.com/llm-ranking-2026/). The live report states "Last updated: October 2, 2026", and its tables did not load in my fetch — [A: Nejumi report](https://forge.coreweave.com/wandb/llm-leaderboard/nejumi-leaderboard4/reports/Nejumi-LLM-Leaderboaed-4--VmlldzoxNDQyMzkxMA).

| Model (setting) | Nejumi 4 total |
|---|---|
| Qwen3.5-9B (reasoning-enabled) | 0.7485 |
| Qwen3.5-4B (reasoning-enabled) | 0.7352 |
| Qwen3-14B (reasoning-enabled) | 0.7233 |
| Nemotron Nano 9B v2 Japanese (reasoning-enabled) | 0.7111 |
| llm-jp-4.1-8b-thinking (reasoning-high) | 0.6921 |
| Gemma 4 E4B-it (no reasoning label) | 0.6692 |
| Gemma 4 E2B-it (no reasoning label) | 0.6564 |
| Qwen3-Swallow-8B-RL-v0.2 (reasoning-enabled) | 0.6552 |

- Qwen3-8B on Nejumi 4: 0.690 total, BFCL v3 0.608, MT-Bench 0.906. Nemotron JP: 0.711, BFCL 0.649, MT-Bench 0.892. NVIDIA's card notes these are not compatible with the original benchmarks — [A: Nemotron card, Feb 2026](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese).
- Reasoning can move Nejumi totals a lot: Solar Pro 4 went from 0.7960 to 0.7207 with reasoning off. Qualiteg gives no off-versus-on pair for Qwen3.5-9B or Gemma 4 — [B: Qualiteg](https://journal.qualiteg.com/llm-ranking-2026/).
- Gemma 4 31B scored 0.8077 on Nejumi 4 in the July edition — [B: Classmethod](https://dev.classmethod.jp/en/articles/local-llm-guide-2026-summer/).

**Others**
- ELYZA-tasks-100: the only numbers I found are old. GPT-4 4.030 and Llama-3-ELYZA-JP-8B 3.655, from ELYZA's own 2024 reporting, as summarised in search — [D: weel](https://weel.co.jp/media/innovator/llama-3-elyza-jp/). Nothing current for these candidates.
- Shaberi and shisa-jp-rp-bench: Shaberi v2.1 uses GPT-5.1 as judge and is not comparable with earlier versions, as summarised in search (exact page not confirmed) — [B: Shisa V2.1 card](https://huggingface.co/shisa-ai/shisa-v2.1-llama3.3-70b). Shisa-published 8B-class numbers are in the Shisa card above. No results exist on it for Gemma 4 E4B or Qwen3.5 that I could find.
- JMTEB is an embedding benchmark (see the embedding section).
- Open Japanese LLM leaderboard (llm-jp): I retrieved no scores.

### Inferences
- The two rankings likely disagree partly because of settings. Nejumi's Qwen entries have reasoning on, but Rina will run thinking off. Gemma's Nejumi rows carry no reasoning suffix. So Qwen3.5-9B's lead over E4B probably overstates what Rina would get. This is inference; Qualiteg does not state what the missing suffix means.
- Qwen3.5-9B's reasoning strength and low roleplay score (0.538) fit one reading: it is smart but less natural as a character. It should be tested as the "intelligence" control rather than the expected winner.
- llm-jp-4-8b has strong roleplay and writing for its size (0.690, 0.670), but its runtime constraints exclude it for now.

### Gaps
- Whether Swallow v2 ran Gemma 4 and Qwen3.5 with thinking on is not stated on the page.
- No published score for Gemma 4 12B on Swallow or in the Qualiteg snapshot. Its place between E4B and 26B is interpolation only.
- Shaberi, Japanese-RP-Bench and ELYZA-tasks-100 have no comparable results for the shortlisted models.

## What is the Spanish quality of those models, and how well do they do JA to ES translation?

### Takeaway
I found no benchmark of JA to ES translation or Spanish conversational quality for any shortlisted model. Spanish must be measured locally. Multilingual claims favour Gemma 4 and Qwen3 over Japan-tuned models, which list only Japanese and English.

### Cited Findings
- Qwen3 claims "Support of 100+ languages and dialects" — [A: Qwen3-8B card](https://huggingface.co/Qwen/Qwen3-8B).
- Gemma 4 claims support across 140+ languages in pre-training and 35+ out of the box. Spanish and Japanese are not named on the card — [A: Google card](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf).
- Language tags for Qwen3 Swallow — [A](https://huggingface.co/tokyotech-llm/Qwen3-Swallow-8B-RL-v0.2), Nemotron JP — [A](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese), and LLM-jp-4.1 — [A](https://huggingface.co/llm-jp/llm-jp-4.1-8b-thinking) cover Japanese and English only. Spanish is not mentioned.
- A local-LLM translation study on FLORES found qwen2.5:14b usually strongest of its three LLMs for Spanish and other Romance targets. NLLB-1.3B still led on Spanish. Gemma 4 and Qwen3.x were not tested (from search summary) — [B: arXiv 2607.26286](https://arxiv.org/pdf/2607.26286).
- An older Iberian study found Mistral Small 3 24B and Gemma 2-9B strong for translation; it predates Gemma 4 (from search summary) — [B: arXiv 2504.03312](https://arxiv.org/pdf/2504.03312).
- The Gemma 4 technical report has Spanish in audio tables (FLEURS, CoVoST), with 10-17% relative gains over Gemma 3n. These are speech figures, not text (from search summary) — [A: arXiv 2607.02770](https://arxiv.org/pdf/2607.02770).
- JP-TL-Bench covers JA and EN only — [B: arXiv 2601.00223](https://arxiv.org/pdf/2601.00223).
- Translate Gemma 4 Sub E4B is a community fine-tune of Gemma 4 E4B for subtitles, with Spanish and Japanese in its top training tier, plus style and formality instructions. Apache-2.0, repo `17slever17/translate-gemma-4-sub-e4b` — [C: Friendli listing](https://friendli.ai/models/17slever17/translate-gemma-4-sub-e4b).
- PromptQuorum rates Qwen3 8B slightly ahead for Spanish and Italian. Methodology is unverifiable — [D: PromptQuorum](https://www.promptquorum.com/local-llms/multilingual-local-llms).
- A Spanish, Catalan, Basque and Galician leaderboard exists; the results surfaced were for Gemma 3 4B, not current models (from search summary, unattributed URL). Treat as unverified.

### Inferences
- Swallow's JA and EN translation columns are the only comparable proxy, and they show Gemma 4 E4B ahead of Qwen3-8B and Qwen3.5-9B. Whether that carries over to Spanish is unknown.
- Nothing measures "keep English technical and gaming loanwords". M-IFEval (constraint-following) is the nearest proxy: Gemma 4 E4B 0.637, Qwen3-8B 0.611, Qwen3.5-9B 0.518. A glossary rule in the system prompt plus the local test is the right approach.
- If same-generation Spanish fails on all candidates, a second pass with Translate Gemma 4 Sub E4B is a fallback worth knowing, but it breaks the "same generation" requirement and adds VRAM or swap time.

### Gaps
- No JA to ES dataset results for any candidate.
- No evidence on neutral versus regional Spanish or on loanword retention.

## Which have reliable tool calling and JSON schema output? Template bugs? Thinking and latency?

### Takeaway
None is fully clean in Ollama today. Gemma 4 has one open bug affecting the exact flow Rina needs (reply after a tool result with `think: false`). Qwen3.5's tool renderer issue is still open with mixed reports. JSON schema with `think: false` needs Ollama 0.31.2 or newer for Qwen and 0.21.1 or newer for Gemma. Keep thinking off for latency and test the flow end to end.

### Cited Findings

**Gemma 4 on Ollama**
- Open: `think: false` gives an empty reply after a tool response because nothing closes the empty thought. Opened 2026-10-08, seen on 0.35.1, 0.40.0 and 0.40.1. PR #18862 is open. Workarounds: leave `think` unset (costs a full thought), or apply the patch — [A: ollama#18861](https://github.com/ollama/ollama/issues/18861).
- A duplicate on 0.40.4 reports that a user-turn output-format instruction helped in its tests, and that setting `think: true` reliably answers — [A: ollama#19044](https://github.com/ollama/ollama/issues/19044).
- Fixed: `format` ignored with `think: false`, closed 2026-04-21 via PR #15678. Fix shipped in v0.21.1 for gemma4 only — [A: ollama#15260](https://github.com/ollama/ollama/issues/15260).
- Fixed: tool calls lost with system prompt plus `think: false` plus tools, shipped in v0.20.7-rc1. Afterwards `gemma4:e4b` with `think: false` often asked clarifying questions rather than calling the tool. A prescriptive system prompt with examples solved it for the reporter — [A: ollama#15539](https://github.com/ollama/ollama/issues/15539).
- Fixed 2026-10-28 via PR #19260: the OpenAI-compatible endpoint uses `reasoning_effort`, not `think`. Send `reasoning_effort: "none"` on `/v1/chat/completions`. Native `/api/chat` with `think: false` works — [A: ollama#19217](https://github.com/ollama/ollama/issues/19217).
- Ollama picks the Gemma template by model name: `e2b` or `e4b` selects `gemma4-small`, and `12b`, `26b`, `31b` select `gemma4-large`. A derived 12B model without `12b` in its name gets the small template. Setting `RENDERER gemma4-large` in the Modelfile fixes it — [C: dev.to, 2026-10-07, on Ollama 0.35.1](https://dev.to/homelabpm/ollama-picks-the-gemma-4-prompt-template-from-the-models-name-3m95).
- Thinking off on Gemma 4 means removing `<|think|>` from the system prompt, or `enable_thinking=False`. E2B and E4B do not emit the empty thought block; others, including 12B, do. Previous thoughts should not stay in history — [A: Google card](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf), [A: Unsloth card](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF).
- A Hermes agent report says Gemma 4 fails simple recall when `tools` are sent. Cause is a hypothesis — [C: hermes-agent#79639](https://github.com/NousResearch/hermes-agent/issues/79639).

**Qwen3 and Qwen3.5 on Ollama**
- Fixed: `format` ignored with think off for Qwen 3.5. Closed 2026-07-07 via PR #15901, and confirmed resolved in 0.31.2 — [A: ollama#14645](https://github.com/ollama/ollama/issues/14645). The #15260 thread says Qwen3 `8b` and `latest` shared this problem, so the same version matters for them — [A](https://github.com/ollama/ollama/issues/15260).
- Open: Qwen 3.5 tool calling maps to a mismatched pipeline; penalty sampling reported missing in the Go runner. Latest substantive reports (2026-08-31 and 09-01) say it persists. A user on 0.30.7 reports a Modelfile override to `qwen3-coder` helps. PR #15224 only fixes import mapping — [A: ollama#14493](https://github.com/ollama/ollama/issues/14493).
- `qwen3.6` can drift from its tool template and the parser then returns HTTP 500 — [A: ollama#16383](https://github.com/ollama/ollama/issues/16383).
- `think: false` was ignored on `/api/generate` for `qwen3.5:9b` while chat works — [A: ollama#14793](https://github.com/ollama/ollama/issues/14793). Status not checked.
- Think plus tools plus Qwen3 gave empty output; leaving `think` unset promotes it to true on thinking-capable models — [A: ollama#10976](https://github.com/ollama/ollama/issues/10976). Status not checked.
- Qwen3-8B has a hard switch (`enable_thinking=False`) and soft `/no_think`, which only works when thinking is enabled. Qwen recommends Qwen-Agent for tool parsing — [A: Qwen3-8B card](https://huggingface.co/Qwen/Qwen3-8B).
- Qwen3.5 does not support the `/think` and `/nothink` soft switch. Use `chat_template_kwargs: {"enable_thinking": false}` — [A: Unsloth Qwen3.5-9B card](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF).

**Nemotron JP**
- Tool format is `<TOOLCALL>[...]</TOOLCALL>`. Thinking is on by default and disabled with `enable_thinking=False`, which inserts `<think></think>` — [A: model card](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese).
- A hands-on on Ollama made correct single and sequential tool calls and extracted seven JSON fields accurately. It needed tools in the system message because its custom Modelfile did not support the native `tools` API, and used separate "think" and "nothink" models — [B: Classmethod, 2026-02-19](https://dev.classmethod.jp/en/articles/nemotron-9b-v2-japanese-handson/).

**llama.cpp fallback**
- Function calling needs `--jinja` (now default). `--reasoning off`, `--reasoning-budget 0`, `--chat-template-kwargs`, `--json-schema` and `response_format` with `json_schema` all exist. Per-request `chat_template_kwargs: {"enable_thinking": false}` is supported — [A: llama.cpp server README](https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md).
- An Ollama user with the Qwen format bug moved to llama.cpp — [A: ollama#14645](https://github.com/ollama/ollama/issues/14645).

### Inferences
- Thinking should be off for Rina. Qualitative reports say character replies improve with it off — [C: tane](https://note.com/tane3628/n/n084f82be2133?hl=en) — and spoken latency cannot absorb it. At about 55 t/s, a 300-token thought would add about 5 seconds (my arithmetic, not measured).
- Rina's flow can avoid the open Gemma bug by splitting phases: routing call with tools, then reply call. Returning the command result as a plain user-role note rather than `role: tool` may sidestep #18861. This needs testing.
- Qwen3 Swallow is the weakest fit here: reasoning cannot be toggled by design and tools are untrained. An empty-think template hack might work, but the card does not support it.

### Gaps
- Current status of ollama#14793 and #10976 was not checked.
- Which release contains PR #19260, and whether Ollama's `hf.co/` import of Nemotron JP exposes native tools, are unconfirmed.
- No systematic tool-calling benchmark for these models under `think: false`. BFCL figures exist only for a few, with thinking settings that differ.

## Exact identifiers, sizes, licences, and estimated VRAM with about 8192 tokens of context

### Takeaway
All six shortlisted candidates have a verified tag or GGUF repo and should fit under 10 GB, though Gemma 4 12B QAT is the tightest. VRAM figures below are my estimates, to be replaced by `ollama ps` measurements.

### Cited Findings

| Model | Ollama identifier and size | Hugging Face GGUF | Licence |
|---|---|---|---|
| Gemma 4 E4B | `gemma4:e4b-it-qat` 6.1 GB; `gemma4:e4b-it-q4_K_M` 6.6 GB — [A](https://ollama.com/library/gemma4/tags) | `unsloth/gemma-4-E4B-it-GGUF` Q4_K_M 4.98 GB, UD-Q4_K_XL 5.13 GB — [A](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF) | Apache 2.0 — [A](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF) |
| Gemma 4 12B QAT | `gemma4:12b-it-qat` 7.2 GB; non-QAT `gemma4:12b-it-q4_K_M` 8.0 GB — [A](https://ollama.com/library/gemma4/tags) | `google/gemma-4-12B-it-qat-q4_0-gguf` Q4_0 6.98 GB — [A](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf); `unsloth/gemma-4-12B-it-qat-GGUF:UD-Q4_K_XL` 6.72 GB — [A](https://huggingface.co/unsloth/gemma-4-12B-it-qat-GGUF/blob/main/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf) | Apache 2.0 — [A](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf) |
| Qwen3-8B | `qwen3:8b-q4_K_M` 5.2 GB (same as `qwen3:8b`) — [A](https://ollama.com/library/qwen3/tags) | `Qwen/Qwen3-8B-GGUF`, `unsloth/Qwen3-8B-GGUF` — [A](https://huggingface.co/Qwen/Qwen3-8B-GGUF) | Apache 2.0 — [A](https://huggingface.co/Qwen/Qwen3-8B) |
| Qwen3.5-9B | `qwen3.5:9b-q4_K_M` 6.6 GB — [A](https://ollama.com/library/qwen3.5/tags) | `unsloth/Qwen3.5-9B-GGUF` Q4_K_M 5.68 GB, UD-Q4_K_XL 5.97 GB — [A](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF) | Apache-2.0 — [A](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF) |
| Nemotron Nano 9B v2 JP | `hf.co/mmnga-o/NVIDIA-Nemotron-Nano-9B-v2-Japanese-gguf:Q4_K_M` (no official library tag found) — [C/A: community GGUF](https://huggingface.co/mmnga-o/NVIDIA-Nemotron-Nano-9B-v2-Japanese-gguf) | Same repo, Q4_K_M 6.53 GB; Q5_K_M 7.07 GB | NVIDIA Nemotron Open Model License, commercial use allowed — [A](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese) |
| Qwen3 Swallow 8B RL v0.2 | `hf.co/mmnga-o/Qwen3-Swallow-8B-RL-v0.2-gguf:Q4_K_M` — [C/A: community GGUF](https://huggingface.co/mmnga-o/Qwen3-Swallow-8B-RL-v0.2-gguf) | Same repo, Q4_K_M 5.03 GB; Q5_K_M 5.85 GB; Q8_0 8.71 GB | Apache 2.0 — [A](https://swallow-llm.github.io/qwen3-swallow.en.html) |

- Licence metadata on the community Nemotron GGUF says "nvidia-open-model-license", which differs in name from the official card — [C/A](https://huggingface.co/mmnga-o/NVIDIA-Nemotron-Nano-9B-v2-Japanese-gguf).
- Classmethod's estimate for Nemotron JP at 4K context: Q4_K_M 8-9 GB, Q5_K_M 9-10 GB — [B](https://dev.classmethod.jp/en/articles/nemotron-9b-v2-japanese-handson/).
- Ollama's default context is 4,096 unless `OLLAMA_CONTEXT_LENGTH` is set, per one guide citing Ollama. It conflicts with other guides saying context scales with VRAM, so set `num_ctx` explicitly — [D: BestLLMfor, 2026-09-29](https://bestllmfor.com/guide/llm-radeon-rx-9070-xt/).
- A rule of thumb gives about 2 GB headroom beyond weights — [D: BestLLMfor](https://bestllmfor.com/guide/llm-radeon-rx-9070-xt/), and about 2.6 GB KV cache at 8K for "Gemma" — [D: markaicode](https://markaicode.com/errors/gemma-4-out-of-memory-error-fix/). Both are low confidence, and no 8K `ollama ps` measurement was found for these tags.

### Inferences
Estimated VRAM at `num_ctx=8192`, `OLLAMA_NUM_PARALLEL=1`, calculated as Ollama file size plus 1 to 2.6 GB. These are not measurements:

| Model | Estimated VRAM | Against 10 GB target |
|---|---|---|
| Qwen3 Swallow 8B Q4_K_M | 6.0-7.6 GB | Comfortable |
| Qwen3-8B Q4_K_M | 6.2-7.8 GB | Comfortable |
| Gemma 4 E4B QAT | 7.1-8.7 GB | Comfortable |
| Gemma 4 E4B Q4_K_M | 7.6-9.2 GB | Fits |
| Qwen3.5-9B Q4_K_M | 7.6-9.2 GB | Fits |
| Nemotron JP Q4_K_M | 8-9.5 GB (Classmethod estimate, widened for 8K) | Fits |
| Gemma 4 12B QAT | 8.2-9.8 GB | Tight |
| Gemma 4 12B Q4_K_M | 9-10.6 GB | May exceed; avoid |

Ollama packages for Gemma and Qwen3.5 appear to include vision weights, which may explain why they are larger than Unsloth's text GGUFs. That is my inference; the Unsloth pages do not mention mmproj. If so, a text-only llama.cpp load could save VRAM.

### Gaps
- Measured VRAM at 8192 tokens on this GPU for any candidate.
- QAT GGUF repo for E4B on Hugging Face was not verified, only the Ollama tag.
- Default quantisation behind `qwen3.5:9b` is not stated on the page, so pin `9b-q4_K_M`.

## Reported throughput on RX 9070 XT or similar RDNA 4 hardware, and the Vulkan versus ROCm picture

### Takeaway
Direct evidence is thin but consistent: on this GPU, Vulkan usually wins generation by about 20 percent and ROCm gives steadier, sometimes higher, prompt processing. One measurement with a shortlisted model gives 62 t/s for Qwen3.5-9B at Q6 on Vulkan. Spoken replies should be comfortable with any shortlisted model if it stays fully on the GPU.

### Cited Findings
- RX 9070 XT, Llama 3.2 3B Q4_K_M, same card, 2026-07-15: Vulkan tg128 about 220 t/s against ROCm/HIP about 179 t/s. pp512 was ROCm 7,361-7,403 against Vulkan 5,589-7,534 (less stable) — [B: llama.cpp #15021](https://github.com/ggml-org/llama.cpp/discussions/15021).
- RX 9070 XT, Llama 2 7B Q4_0, ROCm: pp512 5,055, tg128 101 without flash attention. RX 9070 non-XT shows higher tg (114), which is attributed to version differences — [B: llama.cpp #15021](https://github.com/ggml-org/llama.cpp/discussions/15021); the attribution comes from [D: BestLLMfor](https://bestllmfor.com/guide/llm-radeon-rx-9070-xt/).
- Qwen3.5-9B Q6_K_XL, RX 9070 XT, llama-server Vulkan 62 t/s against vLLM on ROCm 7.2 48 t/s. The author blames vLLM's RDNA 4 support rather than ROCm. Run with `--reasoning-budget 0` and 65,536 context. Dated 2026-03-22 — [B: digtvbg](https://digtvbg.com/blog/llama-server-vulkan-rdna4-vllm-rocm-benchmark/). The comparison is not like-for-like across engines and formats.
- ROCm 7 is said to help RDNA 4 because of WMMA support, reported as a claim only — [C: comment in llama.cpp #15021](https://github.com/ggml-org/llama.cpp/discussions/15021).
- Ollama on Linux requires ROCm v7 for AMD and lists the RX 9070 XT (gfx1201). Vulkan is "enabled by default when the backend is installed". `OLLAMA_VULKAN=0` disables Vulkan; `ROCR_VISIBLE_DEVICES` selects AMD ROCm GPUs — [A: Ollama GPU docs](https://docs.ollama.com/gpu).
- Theoretical ceilings by bandwidth are about 107 t/s for Qwen3.5-9B Q4 and about 91 t/s for Gemma 4 12B Q4. These are upper bounds — [D: BestLLMfor](https://bestllmfor.com/guide/llm-radeon-rx-9070-xt/).
- Ollama updates can materially change speed: Qwen3.6-35B on DGX Spark went from 59.70 to 76.19 t/s between versions — [B: Classmethod](https://dev.classmethod.jp/en/articles/local-llm-guide-2026-summer/).

### Inferences
- Plausible real generation: roughly 50-90 t/s for the 8B to 12B class at Q4 (bracketed by the 62 t/s measurement and the ceilings). Not measured for these exact models.
- A 100-token reply (JA, ES and JSON keys) would take about 1.2-2 s. If the Japanese field comes first and is streamed sentence by sentence to TTS, the first audio can start well under 1 s after prompt processing. Requires parsing partial JSON.
- With short prompts, Vulkan's generation advantage should matter more than ROCm's prompt speed. Long persona and memory prompts may shift this; hence both should be measured.

### Gaps
- No Ollama-measured throughput on RX 9070 XT or RDNA 4 for any shortlisted model.
- No data for Gemma 4 on this GPU, and nothing on Mamba-hybrid Nemotron speed under Vulkan or ROCm.
- Which backend Ollama prefers when both ROCm and Vulkan are available was not established. Check startup logs.

## Which embedding model suits later Japanese and Spanish memory search?

### Takeaway
Start with `qwen3-embedding:0.6b` (639 MB), and use `bge-m3` (1.2 GB) as the comparison. No Japanese or Spanish scores were retrieved for either, so a small local retrieval test should decide.

### Cited Findings
- `qwen3-embedding:0.6b` is 639 MB with 32K context; 4B is 2.5 GB — [A: Ollama tags](https://ollama.com/library/qwen3-embedding/tags).
- `bge-m3` is 1.2 GB, 567M parameters, 8K context — [A: Ollama bge-m3](https://ollama.com/library/bge-m3).
- On MMTEB average, Qwen3-Embedding-0.6B 64.33, 4B 69.45, BGE-M3 59.56. On German MIRACL retrieval, 4B 62.98, BGE-M3 57.59, EmbeddingGemma-300m 56.60. Not Japanese or Spanish — [D: wz-it, about Sept 2026](https://wz-it.com/en/blog/best-embedding-models-german/).
- JMTEB's leaderboard moved to the MTEB Leaderboard on Hugging Face (General Purpose, Language-specific, Japanese). The repo no longer maintains its own — [A: JMTEB repo](https://github.com/sbintuitions/JMTEB). I did not retrieve its numbers. Paper: [A: LREC 2026](https://aclanthology.org/2026.lrec-1.588/).

### Inferences
- A Japanese-only specialist such as ruri-v3 is less attractive because memory search also needs Spanish. Ruri's language scope was not verified here.
- Running embeddings on CPU or loading on demand preserves the GPU budget for the main model. This is not tested.

### Gaps
- JMTEB or MTEB Japanese scores for these two models, and any Spanish retrieval scores.

## Ranked shortlist and test recommendation

### Takeaway
Benchmark Gemma 4 E4B first as the expected default and Gemma 4 12B QAT as the quality upgrade. Keep Qwen3-8B as the stable baseline and Qwen3.5-9B as the intelligence control. Nemotron JP and Qwen3 Swallow 8B are conditional, because neither lists Spanish and each has runtime limits. This ranking is provisional, since no source measures the actual task.

### Cited Findings

Evidence below is drawn from the sections above; identifiers and licences are in the identifiers table.

| Rank | Model and tag | Est. VRAM at 8K | Japanese evidence | Roleplay / writing (Swallow v2) | Spanish | Tools and JSON in Ollama | Thinking off | Main risk |
|---|---|---|---|---|---|---|---|---|
| 1 | **Gemma 4 E4B**, `gemma4:e4b-it-qat` | 7.1-8.7 GB | [Swallow JA 0.484](https://swallow-llm.github.io/leaderboard/index-post.ja.html), [Nejumi 0.6692](https://journal.qualiteg.com/llm-ranking-2026/) | 0.719 / 0.697 (best in budget) | 140+ language claim; not benchmarked | [Format fixed](https://github.com/ollama/ollama/issues/15260); [post-tool empty reply open](https://github.com/ollama/ollama/issues/18861) | `think:false`; no empty block | [Conflicting RP reports](https://note.com/dkvingway/n/n228b82db4d7b?hl=en) |
| 2 | **Gemma 4 12B QAT**, `gemma4:12b-it-qat` | 8.2-9.8 GB | No leaderboard score; [won one summary test](https://masa7an.hatenablog.com/entry/2026/07/31/213305) | Not listed | As E4B | As E4B, plus [renderer by name](https://dev.to/homelabpm/ollama-picks-the-gemma-4-prompt-template-from-the-models-name-3m95) | `think:false`; [empty block emitted](https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf) | VRAM margin, least evidence |
| 3 | **Qwen3-8B**, `qwen3:8b-q4_K_M` | 6.2-7.8 GB | [Swallow 0.491](https://swallow-llm.github.io/leaderboard/index-post.ja.html), [Nejumi 0.690](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese) | 0.605 / 0.590 | [100+ claim](https://huggingface.co/Qwen/Qwen3-8B) | [Format needs 0.31.2+](https://github.com/ollama/ollama/issues/14645) | `think:false` or `/no_think` | [Chinese mix-ins reported](https://masa7an.hatenablog.com/entry/2026/07/31/213305) |
| 4 | **Qwen3.5-9B**, `qwen3.5:9b-q4_K_M` | 7.6-9.2 GB | [Swallow 0.534](https://swallow-llm.github.io/leaderboard/index-post.ja.html), [Nejumi 0.7485 with reasoning](https://journal.qualiteg.com/llm-ranking-2026/) | 0.538 / 0.594 | Not benchmarked | [Tool issue open](https://github.com/ollama/ollama/issues/14493); format 0.31.2+ | `think:false` on chat; [no soft switch](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF) | [Persona break](https://nowokay.hatenablog.com/entry/2026/04/03/181556), weak roleplay; [only one with GPU speed data, 62 t/s](https://digtvbg.com/blog/llama-server-vulkan-rdna4-vllm-rocm-benchmark/) |
| 5 | **Nemotron Nano 9B v2 JP**, `hf.co/mmnga-o/...:Q4_K_M` | 8-9.5 GB | [Swallow 0.503](https://swallow-llm.github.io/leaderboard/index-post.ja.html), [Nejumi 0.7111](https://journal.qualiteg.com/llm-ranking-2026/), [BFCL 0.649](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese) | 0.591 / 0.583 | [JA and EN only](https://huggingface.co/nvidia/NVIDIA-Nemotron-Nano-9B-v2-Japanese) | [Native tools absent in one Modelfile setup](https://dev.classmethod.jp/en/articles/nemotron-9b-v2-japanese-handson/) | Template with `enable_thinking` | Spanish; Mamba under Vulkan unknown |
| 6 | **Qwen3 Swallow 8B RL**, `hf.co/mmnga-o/...:Q4_K_M` | 6.0-7.6 GB | [Swallow 0.510](https://swallow-llm.github.io/leaderboard/index-post.ja.html), [Nejumi 0.6552](https://journal.qualiteg.com/llm-ranking-2026/) | 0.646 / 0.628 | [JA and EN only](https://huggingface.co/tokyotech-llm/Qwen3-Swallow-8B-RL-v0.2) | [Tools untrained](https://huggingface.co/tokyotech-llm/Qwen3-Swallow-8B-RL-v0.2) | [No toggle](https://huggingface.co/tokyotech-llm/Qwen3-Swallow-8B-RL-v0.2) | Thinking latency |

Not shortlisted: LLM-jp-4.1 8B, for its [llama.cpp fork requirement](https://huggingface.co/llm-jp/llm-jp-4.1-8b-thinking-gguf), despite good roleplay in version 4. Re-check if upstream support lands. Shisa V2.1 Qwen3 8B is a possible add-on if a GGUF is confirmed, since it has a [published roleplay score](https://huggingface.co/shisa-ai/shisa-v2.1-qwen3-8b).

### Inferences

**Test recommendation (order and gates)**

1. **Setup.** Use Ollama 0.40.x or newer and record the exact version, because several fixes depend on it. Set `OLLAMA_NUM_PARALLEL=1`, `num_ctx=8192`, a pinned seed, and explicit `think:false` on `/api/chat` for every request. For 12B, keep `12b` in any derived name or set `RENDERER gemma4-large`.
2. **Fit gate (5 minutes per model).** Load, send the real persona prompt, and read `ollama ps`. Must show 100% GPU and 10 GB or less. Eliminate anything that spills to CPU.
3. **Latency gate.** Measure time to first token, time to first complete Japanese sentence, tok/s and total time over 20 replies. Run the top three on both Vulkan and ROCm (`OLLAMA_VULKAN=0`). Target: first Japanese sentence in under 1.5 s (my suggested threshold, adjust to taste).
4. **Conversation quality (main test).** 30 prompts in 5 to 8-turn scenes: small talk, shyness, curiosity, gaming chatter, technical questions, attempts to break persona, and a long-history turn. Blind-rate on these criteria:
   - plain casual form held, with no stray です/ます
   - first and second person stable
   - no Chinese characters or simplified forms leaking into Japanese
   - sounds natural when spoken aloud
   - persona retained when challenged
5. **Spanish subtitle.** In the same replies, check meaning fidelity against the Japanese, neutral Spanish, and a fixed loanword list (for example: boss, build, lag, stream, setup, FPS, patch, loot, shader, driver). Score retention rate and literal-translation errors.
6. **Structured output.** Run 200 requests with a `format` JSON schema such as `{ja, es, emotion, tool?}`. Report parse validity, schema validity, field order (Japanese first enables streaming) and empty-reply count.
7. **Tools.** Run about 50 cases: open a game, read a command result, and cases where no tool applies. Report correct call rate, false-call rate, and clarifying-question rate. Test both native `role: tool` follow-up and the plain-text result variant, since #18861 affects Gemma.
8. **Fallback.** If Ollama's tool or format path fails on the winner, repeat steps 6 and 7 on llama-server with the matching GGUF, `--reasoning off` or per-request `chat_template_kwargs`, and `response_format` with `json_schema`.

**Suggested decision rule.** Conversation quality and Spanish decide first, among models passing the fit and latency gates. If the top two are close, prefer the lighter model, in line with the stated preference. Swallow 8B should only run steps 2 and 3 first: if it cannot answer without a thinking delay, stop there.

**Expected outcome (a prediction, not a finding):** Gemma 4 E4B or 12B QAT wins on character and Spanish, with the tool-result flow handled by a workaround or by the llama.cpp fallback. Qwen3-8B remains the fallback if Gemma's tool flow proves unreliable.

### Gaps
- No evidence measures the exact combined task (in-character Japanese plus Spanish subtitle in one structured reply) for any model. The ranking rests on proxies and anecdotes.
- All VRAM and latency numbers for shortlisted models other than the one Qwen3.5-9B measurement are estimates until tested.
- Bug status can change quickly. Issue states were read on 2026-10-31.
