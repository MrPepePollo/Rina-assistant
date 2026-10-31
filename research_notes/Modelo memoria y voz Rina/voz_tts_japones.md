# Voice cloning law in Japan and licensed local Japanese TTS (as of 31 October 2026)

Not legal advice. Scope is lawful alternatives only: these notes deliberately contain no steps, datasets or models for reproducing Chiemi Tanaka or any other real person. Source quality flags: `kka-ai.com` states it is not lawyer-reviewed; the `yamanaka-bengoshi.jp` article labels itself AI-written and its URL date (27 Aug) predates events it describes (October), so it was evidently updated. Primary sources (MOJ report text, engine READMEs, VOICEVOX and AivisHub pages) were read directly where noted.

## 1. What is the legal and industry status of AI voice cloning in Japan, and does private use matter?

### Takeaway
The user's belief is partly right. Japan has no statute creating a "voice right", but as of October 2026 the Justice Ministry's non-binding guideline and a Tokyo District Court statement (dictum) both place real people's voices within publicity rights, and an Unfair Competition Prevention Act (UCPA) amendment is only under discussion. Purely private, unpublished use sits outside the publicity-right categories as described by the guideline, but it is not a declared safe harbour, and the voice-actor community's position is that consent comes first.

### Cited Findings

**Settled or in force (existing law, court statement)**
- Copyright does not protect a voice as such. A law firm commentary concludes that under current interpretation a voice itself has no copyright, and that performers' neighbouring rights presuppose an act of performance rather than protecting the voice in itself — [Monolith Law, 28 May 2026](https://monolith.law/corporate/ai-voice-rights).
- Performers hold recording and making-available rights over performances (Copyright Act Arts. 91, 92-2), reproduced in the Agency for Cultural Affairs working-team material, which poses (and does not itself resolve in that document) the question of whether copyright reaches AI voices imitating a voice actor. It was prepared from Japan Actors Union input — [Agency for Cultural Affairs, Reiwa 6 working-team document](https://www.bunka.go.jp/seisaku/bunkashingikai/chosakuken/workingteam/r06_02/pdf/94150601_02.pdf).
- The March 2024 "AIと著作権に関する考え方" focused on economic copyright and left neighbouring rights, including voices in performances, for further discussion — quoted in the same [Agency document](https://www.bunka.go.jp/seisaku/bunkashingikai/chosakuken/workingteam/r06_02/pdf/94150601_02.pdf). That "考え方" is described as having no legally binding force — [GameBusiness.jp](https://www.gamebusiness.jp/article/2024/04/19/22981.html).
- **Tsuda Kenjiro case.** Tokyo District Court, 30 Sept 2026, Reiwa 7 (wa) No. 70635. A voice actor asked TikTok's operator to delete videos using a similar narration voice. The court said a person's voice, like a likeness, is a symbol of personality, and that using a voice with customer-attracting power, for the exclusive purpose of exploiting that power, infringes publicity rights. The deletion claim was dismissed because the videos were already gone. The MOJ report expressly characterises the voice statement as dictum (傍論) — [MOJ report v1.1, pp. 9-10](https://www.moj.go.jp/content/001468286.pdf).
- The court did not decide whether the video actually infringed, nor the UCPA claim, according to a non-lawyer-reviewed summary; a law firm confirms the dismissal ground — [kka-ai.com](https://www.kka-ai.com/ai-seiyu-koe-saiban/); [Ito Kai Law Office](https://kai-law.jp/news/guidelines-for-use-of-generative-ai-for-audio/).
- Plaintiff's counsel called it the first explicit ruling placing voice within publicity rights; the plaintiff's side reportedly does not plan to appeal — [Bengo4.com](https://www.bengo4.com/c_18/n_20987/). Finality was not confirmed by reporting as of 19 Oct — [kka-ai.com](https://www.kka-ai.com/ai-seiyu-koe-saiban/). A Taiwanese article headlining this as a "win" appears wrong given the dismissal — [Inside](https://www.inside.com.tw/article/42554-japan-voice-actor-tsuda-tiktok-ai-voice-cloning-ruling).
- Current UCPA provisions can apply case by case, depending on how well known the voice is and how it is used, per METI's explainer — [METI](https://www.meti.go.jp/policy/economy/chizai/chiteki/pdf/shozo_koe.pdf). They require the voice to function as a source indicator — [Yamanaka Law (AI-written article)](https://yamanaka-bengoshi.jp/2026/08/27/ai-koe-shozo-mudan-mohou-paburishiti-ken/).

**Non-binding interpretive guidance**
- MOJ published its study group report, "肖像、声等の無断利用による民事責任の在り方に関する検討会取りまとめ報告書 ―生成AIによるパブリシティ権侵害等に関する解釈指針―", on 7 Aug 2026 and revised it to v1.1 on 22 Oct 2026 to add the judgment — [MOJ page](https://www.moj.go.jp/MINJI/minji07_00400.html). It organises current law and case law rather than creating new law — [MOJ summary](https://www.moj.go.jp/content/001468506.pdf). It created no new exclusive statutory right and does not bind courts — [Yamanaka Law](https://yamanaka-bengoshi.jp/2026/08/27/ai-koe-shozo-mudan-mohou-paburishiti-ken/).
- The report treats both identical and similar voices as potentially the person's "voice". Similarity is weighed together with attached information that evokes the person — [MOJ report](https://www.moj.go.jp/content/001468286.pdf). Its Scenario 2-2 is directly on point: a voice imitating an anime character played by a voice actor, labelled with the character's name. The summary says a character-name label supports finding that the actor's voice was used — [MOJ summary](https://www.moj.go.jp/content/001468506.pdf).
- A character voice that is not a real person's voice has no protectable publicity value (footnote 54). A voice actor's voice can have that value even if their name and face are not widely known (footnote 55) — [MOJ report](https://www.moj.go.jp/content/001468286.pdf). This is the legal basis for preferring a voice that does not derive from a real actor's performance of the character.
- Listed examples of infringing uses include voice messages, audiobooks, AI covers, narration, talking alarm clocks, car navigation, **smart speakers**, and advertising narration — [MOJ report](https://www.moj.go.jp/content/001468286.pdf). Impersonation acts that name the performer generally do not infringe unless the public would mistake them for the person — same source.
- Selling a dataset specialised in a particular voice actor's voice can be infringing. Whether training alone infringes was disputed within the group, although a preventive injunction may be available when a model is trained to output a specific voice — [MOJ report, p. 99 ff.](https://www.moj.go.jp/content/001468286.pdf).
- Accidental resemblance can affect the assessment of fault and tolerance — [MOJ summary](https://www.moj.go.jp/content/001468506.pdf).

**Proposals, not law**
- METI has begun considering naming "肖像" and "音声" in the UCPA. NHK and Nikkei reported it — [NHK](https://news.web.nhk/newsweb/na/nd-20261018de61309); [Nikkei](https://www.nikkei.com/article/DGXZQOUA191MJ0Z11C26A0000000/). One commentary says the 31st subcommittee session (13 Oct 2026) offered two draft directions: adding examples to Art. 2(1)(i), or a new category of unfair competition. Content and timing are undecided — [Yamanaka Law](https://yamanaka-bengoshi.jp/2026/08/27/ai-koe-shozo-mudan-mohou-paburishiti-ken/). A patent firm confirms no statute names a voice right, and cites Asahi reporting of 13 Oct — [Sano International Patent](https://sanopat.jp/wp/column/ai%E3%81%A7%E4%BB%96%E4%BA%BA%E3%81%AE%E3%80%8C%E5%A3%B0%E3%80%8D%E3%82%92%E4%BD%BF%E3%81%86%E3%81%AE%E3%81%AF%E9%81%95%E6%B3%95%EF%BC%9F-%E3%80%8C%E5%A3%B0%E3%81%AE%E6%A8%A9%E5%88%A9%E3%80%8D/).
- The Intellectual Property Promotion Plan 2026 calls for guidance and continued discussion of hard law, including a UCPA amendment — [MOJ summary](https://www.moj.go.jp/content/001468506.pdf).

**Does private personal use matter?**
- Yes, for publicity rights as framed by the report: "商品等" covers commercial use as a business and does not include things used privately — [MOJ report](https://www.moj.go.jp/content/001468286.pdf); [MOJ summary](https://www.moj.go.jp/content/001468506.pdf). This follows the Supreme Court research officer's commentary, which the report itself says reflects a personal view — [MOJ report](https://www.moj.go.jp/content/001468286.pdf).
- But "no profit" is not "no liability". Scenario 4 (no-revenue, curiosity-driven upload) can infringe publicity rights if it draws large view counts and causes actual business harm (a contested view), and can infringe the right not to have one's voice misused, judged by a totality-of-circumstances tolerance test. Those scenarios all involve **online distribution** — [MOJ summary](https://www.moj.go.jp/content/001468506.pdf).
- A keyword search of the v1.1 text (私的, 個人的, 非公開, 自宅, 家庭内) found no analysis of an undistributed voice model used only at home — [MOJ report](https://www.moj.go.jp/content/001468286.pdf). This is a keyword check, not a full reading of the 140+ pages.

**Industry stance**
- "NOMORE無断生成AI" is a group of volunteer voice actors launched 15 Oct 2024, with Ryusei Nakao, Koichi Yamadera, Yuuki Kaji among members; it seeks rule-making and dialogue and does not oppose lawful or welfare uses — [Inside Games](https://www.inside-games.jp/article/2024/10/16/160479.html); [Bengo4](https://www.ben54.jp/news/1765).
- **Correction to the brief:** I found no evidence that NOMORE is a joint campaign of the Japan Actors Union (日俳連) and NAFCA. NAFCA (日本アニメフィルム文化連盟) is an anime-industry body that ran a 2023 survey in which over 70% favoured some legal limits on generative AI — [PR TIMES](https://prtimes.jp/main/html/rd/p/000000001.000192155.html); [Automaton](https://automaton-media.com/en/news/20230914-21651/). In Nov 2024, 日俳連 and two management and studio bodies issued a three-organisation statement — [Nippairen PDF](https://nippairen.com/wp-content/uploads/2024/11/25d2c1a91dc0a1c23acc1f17ee068af4.pdf).
- 日俳連 published its "音声に関する生成AI利用ガイドライン" Ver 1.0 on 15 Oct 2026 (22 articles). It requires written consent at each stage (training, model building, use), voids blanket buy-outs, limits consent terms in principle to one year, and bars AI use of deceased actors' voices in principle — [Ito Kai Law Office](https://kai-law.jp/news/guidelines-for-use-of-generative-ai-for-audio/).
- It is a voluntary standard, binding only those who adopt it by contract, so unauthorised outsiders are not reached and the union seeks legislation. Personal use of general-purpose reading software is among the listed exceptions to its violation measures — [Ito Kai Law Office](https://kai-law.jp/news/guidelines-for-use-of-generative-ai-for-audio/).

### Inferences
- Answer for the user: "seiyuu voices are protected" is a fair short summary for public or commercial use, but the protection comes from civil-law doctrine, not a dedicated statute, and its outer limits are unsettled.
- A private clone would likely fall outside the publicity-right categories as long as it stays private. That is not the same as lawful in every respect: the source recordings, service terms, and any later sharing are separate exposures, and sharing a clip or the model would move it into the scenarios above. Regardless of law, it conflicts with the consent position of the actors themselves. The project's decision not to pursue it stands on ethical grounds alone.
- Do not tune a licensed voice by comparing against the actor's recordings with the goal of matching her. Deliberate imitation plus the character name is the fact pattern the report discusses, whereas a voice that merely shares a broad quality (soft, high) is much less likely to be identified as a specific person. Exact boundaries are unsettled.

### Gaps
- METI's own 31st-session materials could not be opened (HTTP 403), so the two draft options rest on one AI-written law firm article plus press headlines. NHK and Nikkei article bodies were not read.
- The judgment text was not read; only the MOJ addendum and reporting.
- Whether private copying exceptions (Copyright Act Art. 30) or Art. 30-4 would cover source recordings in a private voice model was not verified, nor were any technical protection or platform-term issues. Not needed for the chosen path.
- The IP rights in the Rina character itself (name, design, avatar art) were not researched and are a separate question from voice.

## 2. Are there officially licensed Rina Tennoji or Chiemi Tanaka voice products?

### Takeaway
None found. Three searches surfaced no licensed synthesis product for the character or the actor. This is absence of evidence, not proof.

### Cited Findings
- Searches on the character and actor names combined with 音声合成, AIボイス, 公式, ライセンス returned no such product — [query results included only unrelated products, for example VoiSona Tanaka San](https://voisona.com/talk/artist/tanaka-san_ja_JP/).
- Name collisions to avoid: VoiSona's 田中傘 is a separate fictional voice library — [VoiSona](https://voisona.com/talk/artist/tanaka-san_ja_JP/). Synthesizer V 弦巻マキ is based on a different person (田中真奈美) — [NTT-X Store](https://nttxstore.jp/_II_AH16365448).

### Inferences
- Community-uploaded character-voice pages on third-party hosting sites are not licensed products by appearing in a search; these notes deliberately do not list them.

### Gaps
- I did not check Love Live! official stores, Bandai Namco or Sunrise announcements, or the actor's agency directly, and could not verify casting from a primary page in this research (taken from the brief). Official fixed-recording goods (not synthesis) were outside the search.

## 3. Which local Japanese engines have clear consent-based licences, and how do they compare technically?

### Takeaway
VOICEVOX remains the best fit: documented per-speaker licences, Linux CPU Docker image, and an audio_query schema exposing mora lengths. **AivisSpeech returns 0.0 dummy values for mora lengths, so it cannot drive syllable lip sync from audio_query**, despite its appeal for natural speech. No published CPU real-time factor was found for any engine, so local measurement is required.

### Cited Findings

| Engine | Linux | AMD GPU on Linux | API | Mora timing for lip sync | Licence notes |
|---|---|---|---|---|---|
| **VOICEVOX ENGINE** (site shows 0.26.1) | Docker `cpu-latest`; `nvidia-latest` for GPU; Linux data paths documented — [README](https://github.com/VOICEVOX/voicevox_engine) | No mention of AMD, Vulkan, ROCm or DirectML in README — [README](https://raw.githubusercontent.com/VOICEVOX/voicevox_engine/master/README.md) | HTTP :50021, `/audio_query`, `/user_dict_word` — [README](https://github.com/VOICEVOX/voicevox_engine) | Schema has `consonant_length`, `vowel_length`, `pause_mora` — [model.py](https://raw.githubusercontent.com/VOICEVOX/voicevox_engine/master/voicevox_engine/tts_pipeline/model.py) | Software free for commercial and non-commercial use, credit required, each library has own terms — [terms](https://voicevox.hiroshiba.jp/term/) |
| **AivisSpeech Engine** | Ubuntu 20.04+, Docker CPU and NVIDIA images recommended; desktop app is separate; ≥1.5 GB free RAM — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md) | `--use_gpu` means DirectML on Windows and NVIDIA CUDA on Linux; AMD not mentioned — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md) | VOICEVOX-compatible, default port 10101 — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md) | **None**: `consonant_length`, `vowel_length`, `pitch` always return dummy 0.0 and are ignored — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md) | Engine LGPL-3.0; each model's licence applies — [README](https://github.com/Aivis-Project/AivisSpeech-Engine) |
| **COEIROINK** | Reported on Windows, macOS, Linux; Docker API on :50031 in a hands-on article — [Crystal Method](https://crystal-method.com/?p=25194); [Zenn](https://zenn.dev/sansuke05/articles/ad971fe2607f81) | Not found | HTTP API, Swagger — [Zenn](https://zenn.dev/sansuke05/articles/ad971fe2607f81) | Not verified | Per-library rules, usually with credit; some forbid attacks on real persons — [BOOTH example](https://booth.pm/ja/items/6752002) |
| **SHAREVOX** | Not confirmed | Not found | VOICEVOX-compatible API, core and engine are forks — [GitHub org](https://github.com/SHAREVOX); [YMM4 FAQ](https://www.manjubox.net/ymm4/faq/ゆっくりボイス/SHAREVOX) | Not verified | Terms on sharevox.app (not read) |
| **Style-Bert-VITS2** | UIs and API server checked on Ubuntu Desktop; synthesis runs on CPU, training needs NVIDIA — [README](https://github.com/litagin02/Style-Bert-VITS2) | Not found | API server | Not verified | AGPL-3.0 code, LGPL dictionary module. Bundled models include JVNV, 小春音アミ, あみたろ, subject to their own terms; the doc is a request, not binding terms — [README](https://github.com/litagin02/Style-Bert-VITS2); [Terms](https://www.huggingface.co/spaces/kkvc-hf/Style-Bert-VITS2-AS2/blob/main/docs/TERMS_OF_USE.md) |
| **Irodori-TTS** | Runs on CPU or GPU; a GPU-free laptop reportedly took about a minute for short text in search digests of hands-on pieces — [tex2e](https://tex2e.github.io/blog/python/irodori-tts); [Ondoku3](https://ondoku3.com/en/post/irodori-tts/) | Not found | Library | Not found | Code MIT; weights vary by version: MIT with ethics terms for some v3 (third party) versus Gemma Terms for v4-Large (secondary guide) — [conversion repo](https://huggingface.co/endo5501/audio.cpp); [Oflight](https://www.oflight.co.jp/en/columns/irodori-tts-v4-large-japanese-tts-voice-cloning-2026). Check the upstream card. |
| **VoiSona Talk** | Listings show Windows and macOS only — [Rakuten listing](https://books.rakuten.co.jp/rd/803135058/) | n/a | REST API in beta, :32766 — [manual](https://manual.voisona.com/en/talk/pc/2b6e9bc7efb18014b922c93fcaa8aac4) | Not verified | Paid per voice library; Nurse Robo has its own VoiSona guideline — [PDF](https://voisona.com/static/pdf/ja/nurse-robot-type-t_guidelines.pdf) |
| **A.I.VOICE / A.I.VOICE 2** | No Linux information found | n/a | Not verified | Not verified | Not verified |
| **MoeTTS** | Excluded | - | - | - | Built with real game-audio material around galgame characters, per reporting — [GIGAZINE](https://gigazine.net/gsc_news/en/20221114-moe-tts). No consent basis shown, so it does not meet the requirement. |

**Speed**
- I found no published real-time-factor measurements for VOICEVOX, AivisSpeech, COEIROINK or SHAREVOX on Linux CPU. The commonly cited AivisSpeech figures (0.3 s, 30 s of audio in 0.8 s) concern the paid Cloud API on NVIDIA hardware, not local CPU use — [AivisSpeech README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md); [Search digest of the same](https://github.com/Aivis-Project/AivisSpeech-Engine).
- AivisSpeech Engine is built on ONNX Runtime to run quickly on CPU, and iGPU modes are usually much slower than CPU — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md).
- VOICEVOX exposes `--cpu_num_threads`, and it prefers higher-performance CPU cores on Windows and Linux — [README](https://raw.githubusercontent.com/VOICEVOX/voicevox_engine/master/README.md).
- MIGraphX support on AMD's current install guide lists data-centre GPUs only, with no evidence of use by these engines — [AMD ROCm docs](https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/inference/migraphx.html).

**English loanwords**
- VOICEVOX automatically reads unregistered English words in katakana-style, and `enable_katakana_english=false` disables that. User-dictionary words use `surface`, `pronunciation`, `accent_type` — [README](https://github.com/VOICEVOX/voicevox_engine); [README raw](https://raw.githubusercontent.com/VOICEVOX/voicevox_engine/master/README.md).
- AivisSpeech has a user dictionary with accent, part-of-speech and priority settings, but warns that compound words and English words may not reflect their dictionary entries regardless of priority — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md).

**Licence texts**
- ACML 1.0 allows commercial and non-commercial use, optional credit, and redistribution with the licence attached. It forbids deepfake or official-seeming publication, attacks on real people, misinformation, and fraud — [ACML 1.0](https://raw.githubusercontent.com/Aivis-Project/ACML/master/ACML-1.0.md). ACML-NC is non-commercial — [ACML repo](https://github.com/Aivis-Project/ACML).
- AivisHub filters by ACML 1.0, ACML-NC 1.0, CC0, and custom licences, and tags categories that include オリジナルキャラクター and 実在人物 — [AivisHub](https://hub.aivis-project.com/search?q=%E3%81%95%E3%81%95%E3%82%84%E3%81%8D).

### Inferences
- Keep VOICEVOX for this project: it is the only candidate here with a confirmed timing-bearing schema plus a documented Linux CPU path.
- AivisSpeech can still be used, but lip sync would need another source, such as amplitude-driven mouth movement from the synthesized audio, losing syllable accuracy. Untested here.
- Plan on CPU for any of these on an AMD Linux machine, unless local testing finds otherwise.
- Licence is a statement from the uploader, not proof of consent. On AivisHub, prefer models with a named, credited voice provider.
- For reliable loanwords on AivisSpeech, pre-convert English to katakana before sending text rather than relying on the dictionary.

### Gaps
- No RTF numbers for any engine on the user's hardware.
- COEIROINK and SHAREVOX mora timing, official COEIROINK terms, and current SHAREVOX maintenance were not verified.
- VOICEVOX's values were not sampled from a live engine (nothing installed, per constraints). Units and accuracy of mora lengths come from the schema and from the user's existing plan. `voicevox_core`'s own AMD options were not checked; only the engine README.

## 4. Which licensed voices are described as soft, high, quiet, calm, flat, shy or whispery?

### Takeaway
Nurse Robo Type T is a sound first candidate, and the official list adds several close alternatives with shy or whisper styles. Descriptions are publishers' marketing and style names; none is evidence of acoustic closeness, so a blind listening test decides.

### Cited Findings
Descriptors come from the [VOICEVOX character list](https://voicevox.hiroshiba.jp/). Styles and IDs come from the [voicevox_vvm README](https://raw.githubusercontent.com/VOICEVOX/voicevox_vvm/main/README.md), which also gives the credit strings below. Confirm IDs against `/speakers` on the installed version.

| VOICEVOX speaker | Official descriptor | Relevant styles (talk ID) | Credit and limits |
|---|---|---|---|
| **ナースロボ＿タイプＴ** | 冷静で慎み深い声 (calm, modest) | ノーマル 47, 楽々 48, 恐怖 49, **内緒話 50** | `VOICEVOX:ナースロボ＿タイプＴ`, commercial and non-commercial; [terms](https://www.krnr.top/rules) |
| **琴詠ニア** | 滑らかで無機質な声 (smooth, inorganic) | ノーマル 74 | `VOICEVOX:琴詠ニア` |
| **Voidoll** | 慎ましやかで電子的な声 (modest, electronic) | ノーマル 89 | `VOICEVOX:Voidoll(CV:丹下桜)`; individuals allowed, companies must enquire |
| **暁記ミタマ** | 儚げで浮遊感のある声 (fragile, floating) | ノーマル 122, 哀しみ 124, **ささやき 125** | `VOICEVOX:暁記ミタマ` |
| **ユーレイちゃん** | 柔和な揺蕩う声 (gentle, drifting) | ノーマル 102, 甘々 103, 哀しみ 104, **ささやき 105**, ツクモちゃん 106 | `VOICEVOX:ユーレイちゃん(CV:神崎零)`; non-commercial by default, other commercial use needs prior approval |
| **猫使ビィ** | ピュアであどけない声 (pure, innocent) | ノーマル 58, **おちつき 59, 人見知り 60**, つよつよ 112 | `VOICEVOX:猫使ビィ` |
| **あんこもん** | 抑えめで負けず嫌いな声 (restrained) | ノーマル 113, よわよわ 115, **けだるげ 116, ささやき 117** | See its library terms |
| **中国うさぎ** | 幽玄で初々しい声 (ethereal, fresh) | ノーマル 61, こわがり 63, へろへろ 64 | `VOICEVOX:中国うさぎ` |
| **あいえるたん** | 心地よい物柔らかな声 (pleasant, soft) | ノーマル 68 | `VOICEVOX:あいえるたん` |
| **雨晴はう** | 優しく可愛い声 (gentle, cute) | ノーマル 10 | See its library terms |
| **冥鳴ひまり** | 柔らかく温かい声 (soft, warm) | ノーマル 14 | `VOICEVOX:冥鳴ひまり` |
| **東北きりたん** | 淡麗でつづまやかな声 (clean, compact) | ノーマル 108 | `VOICEVOX:東北きりたん` |
| ずんだもん | 子供っぽい高めの声 (childlike, high) | ささやき 22, ヒソヒソ 38 | Own terms; quite recognisable character |
| 四国めたん | はっきりした芯のある声 | ささやき 36, ヒソヒソ 37 | Own terms |
| 満別花丸 | 生き生きとした際立つ声 | ささやき 71 | `VOICEVOX:満別花丸` |

- Nurse Robo's profile describes a nurse-type robot with a girl's personality — [VOICEVOX Dormitory](https://voicevox.hiroshiba.jp/dormitory/nurserobo_typet/).
- The product page's extracted sample listing shows ノーマル for Nurse Robo, while the VVM README lists four talk styles; rely on `/speakers` — [Product page](https://voicevox.hiroshiba.jp/product/nurserobo_typet/); [VVM README](https://raw.githubusercontent.com/VOICEVOX/voicevox_vvm/main/README.md).

**AivisHub models** (style IDs on model pages are local numbers; the engine generates its own compatible IDs, available from `/speakers` — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md))

| Model | Described as | Styles (local ID) | Licence and consent signal |
|---|---|---|---|
| **コハク** (UUID `22e8ed77-94fe-4ef2-871f-a86f94e9a579`) | Sweet kitten-like young female voice | ノーマル 0, あまあま 1, せつなめ 2, **ねむたい 3** | ACML 1.0; CV ねゆたろ credited; credit request "AivisSpeech: コハク" — [AivisHub](https://hub.aivis-project.com/aivm-models/22e8ed77-94fe-4ef2-871f-a86f94e9a579) |
| **天深シノ** (UUID `0f6821f4-9f86-4da1-a41a-fbe6fff9ca88`) | Gentle voice, angel character | ノーマル 0, じょうきげん 1, ふきげん 2, **ささやき 3** | ACML-NC 1.0; no named CV or consent note on the page — [AivisHub](https://hub.aivis-project.com/aivm-models/0f6821f4-9f86-4da1-a41a-fbe6fff9ca88) |
| **まお** (UUID `a59cb814-0083-4369-8542-f51a29e72af7`) | Young female, original character | ノーマル, ふつー, あまあま, **おちつき**, からかい, せつなめ | Licence not confirmed — [AivisHub search](https://hub.aivis-project.com/search?q=%E3%81%BE%E3%81%8A) |

### Inferences
- Suggested blind test list for an evocative quiet voice (ordering is judgement, not measurement): Nurse Robo 47 and 50, 琴詠ニア 74, 猫使ビィ 60 and 59, 暁記ミタマ 122 and 125, Voidoll 89, ユーレイちゃん 105, あんこもん 116. Test with neutral sentences and judge against the brief ("soft, high, calm, slightly flat"), not against recordings of the actor.
- ささやき and 内緒話 styles may be tiring as a default and may reduce intelligibility; better for occasional emphasis or quiet moments.
- For a voice with named CV credits (Voidoll, ユーレイちゃん), the licence is the consent framework to rely on; follow the credit string exactly.
- The credit is required by the VOICEVOX terms upon use, with no carve-out I could find for private projects, so show it in the app's about screen or README.

### Gaps
- No listening test possible here; all fit judgements are subjective and unverified.
- Terms for 雨晴はう, あんこもん, ずんだもん and 四国めたん were not checked individually for credit wording.
- AivisHub surfaced only a subset of its results per search; other suitable models may exist.

## 5. What parameters shape perceived voice in VOICEVOX-compatible engines, and what are the limits?

### Takeaway
Parameters shape delivery and only mildly shift apparent pitch; they do not change the underlying speaker identity. VOICEVOX and AivisSpeech differ on key parameters, so settings do not transfer between them.

### Cited Findings
- VOICEVOX AudioQuery exposes `speedScale`, `pitchScale`, `intonationScale`, `volumeScale`, `prePhonemeLength`, `postPhonemeLength`, `pauseLength`, `pauseLengthScale` — [model.py](https://raw.githubusercontent.com/VOICEVOX/voicevox_engine/master/voicevox_engine/model.py).
- In AivisSpeech, `intonationScale` instead means style emotion strength (0.0-2.0), is ignored on Normal style, and can sound wrong or monotone when too high. `tempoDynamicsScale` is added. Changing `pitchScale` from 0.0 may degrade quality. `pauseLength` and `pauseLengthScale` are ignored. Consonant and vowel fields are read-only — [README](https://raw.githubusercontent.com/Aivis-Project/AivisSpeech-Engine/master/README.md).

### Inferences
- In VOICEVOX, lower `intonationScale` gives a flatter delivery, slightly raised `pitchScale` gives a higher impression, slightly lower `speedScale` gives a calmer pace, and longer pauses add a hesitant feel. Reasonable first grid to test (untested, not from a source): speed 0.92-1.0, pitch 0.00-0.06, intonation 0.6-0.9, volume 0.8-1.0.
- Limits: these are global settings on a fixed speaker model. Large pitch changes usually introduce artefacts, and vocal-tract character, breathiness, and speaker identity cannot be fully moved through them. Character impression also depends on sentence style and the assistant's wording, which can do more than parameters.
- Lip sync (VOICEVOX): mora durations will need to account for `speedScale`, leading silence from `prePhonemeLength`, and any pause overrides. Verify the mapping on a live engine before relying on it.

### Gaps
- Official numeric ranges and pitch-scale units for VOICEVOX were not found in the fetched files; the grid above is a starting guess.

## 6. What lawful paths exist to a custom voice?

### Takeaway
Two clean routes: commission a consenting voice actor with a written contract, or record one's own voice. Neither should aim to replicate a third person. This section stays at contract and governance level by design.

### Cited Findings
- 日俳連's guideline is the practical benchmark for commissioning: written, stage-specific consent (training, model, use), no blanket buy-outs, consent normally capped at one year, no deceased-actor use without exception approval — [Ito Kai Law Office](https://kai-law.jp/news/guidelines-for-use-of-generative-ai-for-audio/). Its pillars are prior consent, fair compensation, and data control, with immediate-stop and model-deletion demands as remedies; it has no binding legal force — [Bengo4, 17 Oct 2026](https://www.ben54.jp/news/4020).
- JPchain offered a model-creation service, "まるなげボイス(α) by Aivis Project", from Dec 2024 from ¥50,000 with existing data or ¥80,000 with recording. The article does not state consent requirements, so its current terms need checking — [gamebiz](https://gamebiz.jp/news/397066).
- Style-Bert-VITS2 asks users to check and follow each model's own terms, which shows that per-model conditions are the norm in this ecosystem — [Terms](https://www.huggingface.co/spaces/kkvc-hf/Style-Bert-VITS2-AS2/blob/main/docs/TERMS_OF_USE.md).
- Irodori-TTS upstream cards reportedly bar impersonation without consent and require consent for cloning — [conversion repo note](https://huggingface.co/endo5501/audio.cpp).

### Inferences
- Even with a contract, deliberately making a commissioned voice sound like a specific performer, or presenting it through a character's name, could still raise the identification issues the MOJ report describes (similarity plus attached information).
- A commission brief should describe qualities ("soft, high, calm, slightly flat") and exclude any reference to a named performer. The contract should cover scope (private use versus any publication), training and retention, model deletion, term, payment, and whether the agency or a third party also holds rights.
- For this private assistant, the licensed stock route (VOICEVOX) is proportionate. A commission only makes sense if the project later needs a distinctive identity or public release.
- The commissioned performer's voice is also protected, so permissions should be written even when the output is only used privately.

### Gaps
- No Japanese rate cards for private AI-voice commissions; no standard consent template located beyond the guideline itself (the full guideline text was not read; only a law firm summary).
