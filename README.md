# Autonomous DB Tuner · v4.8.19

[Stabilizasyon raporu](RELEASE-v4.8.19.md) · [Ön kayıt](STABILIZATION-v4.8.md) · [Kurulum](OPERATOR-v4.8.md) · [Ölçümler](evidence4819/)

Ölçüm girişimleri hedefte onayla aynı kilidi kullanır. v4.8.9'dan geçerken `tools.install48` kurulumunu güncelle ve yalnız toplayıcıya ayrı ölçüm rolü ver. Kararlar varsayılan olarak kapalıdır. Uzun günlük kopyası, profil kotaları ve havuz yeniden kullanımı güncellendi. 24 saatlik kabul ve saha pilotu v4.9 kapsamındadır.

## v4.8.9

[Karşılaştırmalı sonuçlar](RELEASE-v4.8.md) · [Panel kurulumu ve geri dönüş](OPERATOR-v4.8.md) · [Kabul sözleşmesi](PROTOCOL-v4.8.md) · [Kanıtlar](evidence48/) · [v4.9](ROADMAP-v4.9.md)

**4.8.9** · Örnek rapor ile canlı profil ayrıldı. Aynı karar CLI, API, tarayıcı ve JSON'da tek sözleşmeyle sunulur. İnsan onayı ve telafi talebi PostgreSQL'e kaydedilir. Uygulama ve geri alma ayrı worker gerektirir. Yeni operatör servisi açıkça yapılandırılmalı. İzleme API'sinin hakları değişmedi.

**4.8.9 in English** · A dedicated operator console with profile-scoped access, evidence checks, approval, rejection, cancellation, emergency stop and compensation requests. Execution remains off by default. A separate worker handles authorized physical changes. Only disposable PostgreSQL 16 targets were used.

## v4.7.9

[Karşılaştırma](RELEASE-v4.7.md) · [Operatör kılavuzu](OPERATOR-v4.7.md) · [Kabul sözleşmesi](PROTOCOL-v4.7.md) · [Kanıtlar](evidence47/) · [v4.8](ROADMAP-v4.8.md)

**4.7.9** · Hedefe göre işlem sınırı, gözlem boşluğu, ayrı denetçi, fiziksel kopya karantinası, olay kopyası ve çift depo kurtarma provası. Uygulama varsayılan kapalı. Mevcut v4.6 kurulumuna denetçi eklemek için ayrı DBA geçişi gerekir.

**4.7.9 in English** · Per-target admission, observation gaps, a restricted watchdog, restored-cluster quarantine, journal mirroring and paired policy recovery. Execution stays off by default. The watchdog requires explicit database provisioning.

## v4.6.9

[Karşılaştırma](RELEASE-v4.6.md) · [Operatör kılavuzu](OPERATOR-v4.6.md) · [Kabul sözleşmesi](PROTOCOL-v4.6.md) · [Kanıtlar](evidence46/) · [v4.7](ROADMAP-v4.7.md)

**4.6.9** · İnsan onayıyla tek bir B-tree indeksini ayrı süreçte uygulama, katalogla uzlaşma ve operatör onaylı telafi. Varsayılan kapalı. Yalnız atılabilir PostgreSQL 16 ortamında sınandı. Canlı izleme yoluna DDL veya ML yetkisi eklenmedi.

**4.6.9 in English** · An opt-in, separately authorized PostgreSQL 16 worker for a single allowlisted B-tree design. The target-local ledger commits with DDL. Reconciliation and operator-requested compensation recheck physical identity. Tested on disposable databases only.

## v4.5.9

[Karşılaştırma ve tekrar komutları](RELEASE-v4.5.md) · [Kabul sözleşmesi](PROTOCOL-v4.5.md) · [Kanıtlar](evidence45/) · [v4.6 hazırlığı](ROADMAP-v4.6.md)

**4.5.9** · Ayrı şema, şablon ve zaman bloklarında 300 sentetik PostgreSQL kararının çevrimdışı değerlendirmesi. Dört aile tahmin eşiklerini geçti. Üç indeksli ailede önceki gözlem kullanıldı. Öğrenen politika deneysel kaldı. Canlı izleyicinin izinleri ve sıralaması korundu.

**4.5.9 in English** · Reproduce the offline model and policy study with `python -m tools.evaluate45 replay evidence45` in the recorded environment. Predictions passed for four of five workload families. Policy superiority remains inconclusive. No live execution path was enabled.

## v4.4.19

[Stabilizasyon raporu](RELEASE-v4.4.19.md) · [Ölçüm sözleşmesi](STABILIZATION-v4.4.md) · [Ölçümler](evidence419/) · [v4.5 hazırlığı](ROADMAP-v4.5.md)

**4.4.19** · JOIN anahtarları aynı eşitlikler için tutarlı sırada oluşturulur. Gözlem raporundaki isteğe bağlı `review_candidates` alanı karma OR ve bazı metin fonksiyonları için yalnız operatör incelemesi önerir. İzleyici her süreçte en fazla 1.024 analiz sonucu tutar. Sorgu istatistikleri ve indeks varlığı yeniden değerlendirilir. Portföy araması birlikte ölçülen faydayı kullanır.

**4.4.19 in English** · Stable join keys, review-only hints for simple OR and text expressions, bounded context-aware reuse of analysis results, faster flat projections and pairwise ranking with measured joint scores. No new execution permission.

[4.4 kabul raporu ve tekrar komutları](RELEASE-v4.4.md) · [Ham ölçümler](evidence44/) · [4.5 deney tasarımı](ROADMAP-v4.5.md)

**4.4.9** · Salt okunur izleyici en fazla 2.500 görünür tabloyu 500'lük sayfalarla tarar. Varsayılan ilk 100 sorgu korunur. `python monitor_cli.py --profile sales --full` veya `GET /profiles/sales?full=true` ile sınır 1.000 olur. `selection.complete` ve `coverage.eligible_workload_pct` alanlarından kapsamı denetleyin. Katalog eksikse `partial` raporu öneri içermez. Boyut kalibrasyonu laboratuvarda isteğe bağlıdır.

**4.4.9 in English** · The read-only monitor pages through up to 2,500 tables. Use `--full` to sample up to 1,000 statements. Check `selection.excluded_ms` for eligible time beyond the limit. Incomplete catalogs produce no suggestions. Size calibration remains opt-in in the lab. Joint search considers index interactions.

[Karar ölçümleri ve kurulum](RELEASE-v4.3.md) · [16 alanın denetimi](AUDIT-v4.3.md) · [v4.4 hazırlığı](ROADMAP-v4.4.md) · [v5.0 planı](ROADMAP-v5.0.md)

**4.3.9** · İzleme profillerinde iki yeni kayıt sonrası gölge raporuna dönemle ilişkili aday kimlikleri eklenir. Ham sorgu metni metadata deposuna aktarılmaz. Onay deneyi yalnız atılabilir PostgreSQL kopyasında çalışır ve oluşturulan indeks geri alınır. Kalıcı indeks uygulama yolu eklenmedi. Karma trafik ölçümü ve öğrenen politika değerlendirmesi çevrimdışıdır.

**4.3.9 in English** · The read-only shadow report links active candidates across two compatible snapshots. Mixed traffic budgets, family calibration and policy replay run offline. The approval exercise creates and rolls back one index on a disposable clone. No live DDL endpoint is exposed.

**PostgreSQL 16 · HypoPG · pg_stat_statements · SQLGlot · FastAPI**

[Türkçe](#türkçe) · [English](#english) · [Quick start / Hızlı başlangıç](#quick-start) · [Tests / Testler](#tests)

## Türkçe

**4.2.9** · [Kabul ölçütleri](ROADMAP-v4.2.md) ve [ölçümler ve tekrar komutları](RELEASE-v4.2.md). Geçmişi kurulu bir profil için iki kayıttan sonra `python monitor_cli.py --profile sales --shadow` veya `GET /profiles/sales/shadow` ile önce incelenecek sorguları okuyun. Gölge raporu DDL çalıştırmaz. Model ve ajan deneyleri varsayılan üretim politikalarını değiştirmez.

**Yerel performans denetimi** · [Sürüm geçmişi, P95 ölçümleri ve bağlantı ayarları](AUDIT-v4.1.md). Bu değişiklik aşağıdaki v4.1.9 sürüm ölçümlerinden sonra uygulandı.

**4.1.9** · [Yerel sürüm raporu ve tekrar komutları](RELEASE-v4.1.md). İzleme servisi kayıtlı SQL'i çalıştırmaz. Bileşik adayların fiziksel deneyi için yalnızca gözden geçirilmiş örnekleri ayrı ve tek kullanımlık bir PostgreSQL kopyasında `index_lab.py` ile çalıştırın.

**4.1.2 iş paketi** · [Dönemsel sorgu sayaçları](ROADMAP-v4.1.md#delta). İki yeni analiz kaydından sonra `python monitor_cli.py --profile sales --delta` veya `GET /profiles/sales/delta` ile son aralığı inceleyin. Karşılaştırılamayan sayaçlar sıfır kabul edilmez.

**4.1.1 iş paketi** · [Merkezi PostgreSQL geçmişi ve kurulum](ROADMAP-v4.1.md#metadata). İsteğe bağlıdır. Normal GET raporları kayıt oluşturmaz. Kayıt için ayrı metadata veritabanı, TUNER_METADATA_DSN ve hedef kimliği okuma yetkisi gerekir.

**4.1.8** · [Profil erişimi ve bağlantı kesintisi testleri](ROADMAP-v4.1.md). Monitor HTTP servisinde profil ayrımı için `TUNER_MONITOR_ACCESS` kullanın. Eski tek token modu tüm profillere erişir. İki modu birlikte kullanmayın.

**4.1.0** · [Danışman doğruluğu ve analiz kapsamı](ROADMAP-v4.1.md). İzleme raporundaki `selection` örneklem sınırını, `coverage` seçilen kayıtların ne kadarının çözümlendiğini gösterir.

**4.0.9** · [Çoklu PostgreSQL izleme ve deneyler](MONITOR-v4.0.md). Gerçek hedeflerde ayrı `monitor_cli.py` ve `monitor_api:app` kullanın. Demo komutları laboratuvar içindir. Tam testler geçici rol oluşturma ve pg_read_all_stats verme yetkisi de gerektirir.

**3.9.7** · [Mimari ve kararlar](ARCHITECTURE-v3.9.md) · [Bağımlılık grafiği](architecture-397.json) · [Değişiklikler](CHANGELOG.md)

Tek sunucu süreci için eşzamanlı dinamik HTTP istek sınırı 8. Sınır dolduğunda 503 ve Retry-After döner. Analiz kilidi çakışması 409 döndürür. Döngü hatalarında kod alanlarını kullanın. Bağlantı profilleri Python API üzerinden seçilir. Varsayılan profil için DATABASE_URL, TUNER_DSN, ardından yerel ayarlar kullanılır. Eski schema_seed importları korunur.

**3.8.7** · [Teknik özet ve mimari](TECHNICAL-v3.8.md) · [Sürüm geçmişi](CHANGELOG.md) · [Deney günlüğü](ROADMAP-v3.8.md)

Windows x64 ve Python 3.11 için temiz bir sanal ortamda aşağıdaki komutlar test araçları dahil doğrulanan sürümleri kurar. Diğer platformlarda aşağıdaki genel kurulum bölümünü kullanın.

~~~powershell
python -m pip install -r requirements-win-py311.lock
python -m pip check
python -m playwright install chromium
~~~

Kaynak paketi eğitim verisi ve model içermez. ML deneylerini tekrarlamak için ayrılmış demo sunucusunda önce `python dataset_builder.py`, ardından `python ml_predictor.py` çalıştırın. Bu komutlar yerel eğitim verisini ve modeli yeniler.

**v3.8** · [Denetim raporu](AUDIT-v3.8.md) · [Ham ölçümler](audit-v38.json)

**v3.7 · DBA Assistant** — Panelde “C3'teki gerçek kazanç neden düştü?” veya “C3 ile Q3'ü karşılaştır” diye sorun. Asistan Q1–Q5 ve C1–C5 için şablon başına son 200 kaydı yerelde inceler. Aynı adayın son iki ölçümünü, güncel planı ve HypoPG alternatiflerini ayırır. Tek sorgulu bir yanıttan sonra “Peki hangi indeks?” gibi devam soruları sorabilirsiniz. **Tekrar doğrula** seçilen indeksi geçici olarak oluşturur. Yazmalar bekleyebilir. Isınma sonrası her durumda beş ölçümün medyanı gösterilir. Deneme geri alınır, geçmiş ve politika güncellenmez.

PostgreSQL e-ticaret demosu için indeks, sorgu ve ayar önerilerini karşılaştırır. Her çağrı **tek bir döngü** çalıştırır. Doğrulama gerçek sorgu ve indeks maliyeti doğurur. Deney değişiklikleri geri alınır, ölçümler ve öğrenilen politika saklanır. Üretime otomatik dağıtım veya sürekli çalışan bir zamanlayıcı yoktur.

### Bir döngü nasıl çalışır?

1. **İş yükü.** [Collector](workload_collector.py) ilk okumada başlangıç sayaçlarını kaydeder. [Orchestrator](orchestrator.py) sonraki aralıklarda toplam çalışma süresi artışına (`weighted_cost_ms`) göre en fazla beş uygun sorgu seçer. Bağlama değerleri bilinmeyen parametreli sorgular `skipped_unparameterized` olarak listelenir. Seçilebilir sorgu kalmazsa `source="demo"` ile Q1–Q5 kullanılır. Gerçek ve demo kaynaklarının politika anahtarları ayrıdır.
2. **Seçim.** [SQLGlot analizi](analyzer.py) ve [HypoPG](simulator.py) adayları tek tek değerlendirir. [Global 0/1 knapsack](budget_optimizer.py) tüm iş yükü için tek bir 5 MiB varsayılan bütçe kullanır. Gerçek iş yükünde her sorgunun göreli plan kazancı aralık maliyetiyle ağırlıklandırılır. `POST /optimize-budget` ise sabit Q1–Q5 üzerinde ağırlıksız çalışır.
3. **Birleşik plan.** `naive_sum_cost_drop` bağımsız kazanımların toplamıdır. Seçilen indekslerin tümü HypoPG'de aynı anda etkinleştirilir. `combined_cost_drop = baseline_cost - final_cost` ve `total_cost_drop` bu birleşik planın maliyet düşüşünü verir. Bunlar planlayıcı birimleridir. Seçim bağımsız faydalara dayandığı için etkileşimler altında en iyi küme garanti edilmez.
4. **Karar ve öğrenme.** [Bandit](bandit_agent.py), sorgu başına ilk uygun seçilmiş indeksi de dikkate alarak `add_index`, `rewrite_query`, `tune_config`, `analyze_stats` veya `no_op` seçer. Doğrulama seçilen aksiyonu ayrı ölçer. PostgreSQL'deki `tuning_history.cycle_metrics` kaydı SQLite politikasına aktarılır. Bekleyen olaylar sonraki doğrulamalı döngüde olay kimliğiyle tekilleştirilerek yeniden denenir.

Önce `POST /analyze` ile demo tablolarını hazırlayın. `POST /orchestrate/run` varsayılan olarak doğrulama yapar. Panel ve CLI varsayılan olarak `EXPLAIN` ve HypoPG ile simülasyon yapar. `verify=false` hedef sorguları yürütmez ve politikayı güncellemez. Sonucu `status`, `verified_count`, `failed_count` ve `policy_updated` ile kontrol edin. Ölçümü tamamlanan bir kayıt politika yazımı sırasında başarısız olabilir.

### Geçmiş ve rapor kapsamı

| Arayüz | Kapsam |
| --- | --- |
| `GET /history?limit=100&offset=0` | En büyük kimlikten başlayarak `LIMIT/OFFSET` uygular. Sayfa boyutu 1–500, ofset en az 0. |
| `/anomalies`, `/feedback/summary`, `/root-cause`, `/health-score` | Aynı son 200 kayıt. HypoPG hata hesabı yalnızca tahminli indeks ölçümlerini içerir. |
| `GET /reports/dba?days=7` | Varsayılan son yedi gün. `until` bitişi, `since` verilirse `days` yerine başlangıcı belirler. ISO 8601 aralığı `[since, until)`, saat dilimi yoksa UTC. Tüm dönem kayıtları kullanılır. JSON varsayılandır, Markdown için `format=markdown` eklenir. |

Dönem raporunda ortalama kazanç kayıt yüzdelerinin aritmetik ortalamasıdır. Boş dönemde `null` döner. Sağlık sayaçları ve bilinen şablonların planları günceldir. RCA olası nedenler sunar. Asistanın özeti ortak tanı penceresinden üretilir.

### v3.0–v3.6

| Sürüm | Özellikler |
| --- | --- |
| 3.0 | SQLite üzerinde bağlamsal Bandit, UCB1, epsilon-greedy, geçmişten başlangıç, öneri ve geri bildirim. |
| 3.1 | DBA Assistant yerel kanıtlarla yanıtlar. İsteğe bağlı `GEMINI_API_KEY` ile yalnızca konu ve filtrelenmiş kanıtlar gönderilir. Anahtar yoksa veya istek başarısızsa yerel kurallar çalışır. |
| 3.2 | CLI ve API üzerinden tek döngü, doğrulama ve ödül kaydı. |
| 3.3 | Tarih aralıklı DBA raporu, katalogdan benzersiz anahtar denetimi ve çift yönlü `EXCEPT ALL` ile NULL ve tekrarları koruyan sonuç karşılaştırması. |
| 3.4 | Global bütçe, birleşik simülasyon, kaynak ayrımı, üç denemeli ayar araması, aksiyona göre geri bildirim, döngü durumu ve politika kurtarma. |
| 3.4b | Sayfalama, ortak tanı penceresi, sütun takma adlarının çözümü, dış `ORDER BY` için sıra kontrolü ve panelde doğrulama seçeneği. |
| 3.5 | İndeks türü, sütun sayısı ve bütçe payı Bandit bağlamına girer. Gecikme kazancı iş yüküne göre ağırlıklandırılır, depolama ve yazma cezaları düşülür. IsolationForest her ölçümü aynı adayın önceki 15–30 kaydıyla değerlendirir. |
| 3.6 | Yerel Chart.js ve CSS ile çevrimdışı panel. İş yükü toplama, son örnek özeti, indeks denetimi, SQL inceleme, gün seçimi ve manuel Bandit önerisi. Sabit tohum, deterministik yazma örneklemesi ve ortak DDL üretimi. |

### Ölçümlerin sınırları

- `setseed(0.42)` rastgele dağılımı sabitler. Tarihler `current_date` değerine bağlıdır. Geçici tablolarda 1.100 satırlık karma değerine göre seçilmiş örnek ve 100 satırlık INSERT/UPDATE denemeleri kullanılır. Donanım, önbellek ve eşzamanlılık süreleri değiştirir.
- Partial, INCLUDE ve BRIN adayları uygun tek tablolu sorgularla sınırlıdır. Rewrite karşılaştırması mevcut veri anında yapılır. Eşit sıralama anahtarları farklı satır sıraları üretebilir. ML tespiti seçilen pencere içinde yeterli geçmiş gerektirir.
- Önceki sabit demo ölçümleri Q1–Q5 için ortalama %95,5, C1–C5 için yaklaşık %20 süre kazancı bildirdi. Planlayıcı modelinin önceki GroupKFold sonucu R² 0,739 ve MAE 6,247 ms idi. Bu değerler v3.6'da yeniden ölçülmedi.
- **Son yerel v3.6 koşusu — 101 passed, 1 warning, 0 atlanan test.** Starlette, TestClient ile httpx kullanımı için uyarı verdi. PostgreSQL 16, HypoPG, pg_stat_statements ve dış HTTPS istekleri engellenmiş Chrome kullanıldı. Panelin çalışması için yerel API ve veritabanı gerekir.

## English

**4.2.9** · After two saved captures, use `python monitor_cli.py --profile sales --shadow` or `GET /profiles/sales/shadow` to rank observed work. No SQL replay, DDL or policy updates occur on this path. [Release experiments and limitations](RELEASE-v4.2.md).

**Work package 4.1.2** · [Workload deltas (TR)](ROADMAP-v4.1.md#delta). After two captures use `--profile sales --delta` or `GET /profiles/sales/delta`. Only comparable counters contribute to observed totals.

**Work package 4.1.1** · [Optional central PostgreSQL history (TR)](ROADMAP-v4.1.md#metadata). Initialize metadata.sql on a separate database, configure TUNER_METADATA_DSN and allow the monitoring role to read the target cluster identifier. Use --profile NAME --capture or --history.

**4.1.8** · [Per-profile access and connection recovery (TR)](ROADMAP-v4.1.md). Use `TUNER_MONITOR_ACCESS` on the monitoring HTTP service for scoped access. The legacy single token grants access to all profiles. Configure only one mode.

**4.1.0** · [Advisor correctness and coverage (TR)](ROADMAP-v4.1.md). Monitor reports now distinguish SQL sampling limits from predicate resolution and execution-time coverage within the sample.

**4.0.9** · [Multi-target monitoring (TR)](MONITOR-v4.0.md). Use `monitor_cli.py` and `monitor_api:app` for real targets. Keep demos in a lab. Full tests also require creating temporary roles and granting pg_read_all_stats.

**3.9.7** · [Architecture notes (TR)](ARCHITECTURE-v3.9.md) · [Import graph](architecture-397.json). The HTTP application accepts eight concurrent non-static requests per process. Excess requests receive 503 and Retry-After. An exclusive analysis conflict returns 409. Cycle errors now use stable categories. Database profiles are available through Python.

**3.8.7** · [Architecture and results (TR)](TECHNICAL-v3.8.md) · [Change history (TR)](CHANGELOG.md). The optional Windows x64 Python 3.11 lock file includes test tools. Use requirements.txt on other platforms. Train locally before running model-dependent experiments.

**v3.8** · [Audit and reproduction steps (TR)](AUDIT-v3.8.md) · [Raw measurements](audit-v38.json)

**v3.7 · DBA Assistant** — Ask about Q1–Q5 or C1–C5 in Turkish, or compare two templates. The local diagnostic path reads up to 200 records per template, distinguishes repeated measurements of the same candidate from current plans and HypoPG alternatives, and supports follow-up questions. **Tekrar doğrula** builds the selected index inside a rollback transaction. Writes may wait. It compares two medians of five runs after warm-up and leaves history and policy unchanged.

Compare index, query and configuration recommendations on a PostgreSQL commerce demo. Each invocation runs **one cycle**. Verification runs real queries and may build indexes. Trials roll back while measurements and policy updates persist. There is no built-in scheduler or automatic production deployment.

### How one cycle works

1. **Workload.** The [collector](workload_collector.py) saves a baseline on its first sample. The [orchestrator](orchestrator.py) selects up to five eligible queries by interval execution time (`weighted_cost_ms`). Parameterized queries with unknown bindings appear as `skipped_unparameterized`. If no eligible queries remain, Q1–Q5 run with `source="demo"`. Live and demo workloads have separate policy keys.
2. **Selection.** [SQLGlot analysis](analyzer.py) and [HypoPG](simulator.py) evaluate individual candidates. A [global 0/1 knapsack](budget_optimizer.py) shares one storage budget across the workload, defaulting to 5 MiB. For live workloads, each query's relative plan gain is weighted by its interval cost. Standalone `POST /optimize-budget` uses unweighted Q1–Q5.
3. **Combined plan.** `naive_sum_cost_drop` sums independent gains. HypoPG activates all selected indexes together. `combined_cost_drop = baseline_cost - final_cost` and `total_cost_drop` report the combined reduction in planner cost units. Selection uses independent benefits, so interacting indexes can make the chosen set suboptimal.
4. **Decision and learning.** The [bandit](bandit_agent.py) considers the first eligible selected index per query and chooses `add_index`, `rewrite_query`, `tune_config`, `analyze_stats` or `no_op`. Verification measures each chosen action separately. PostgreSQL stores the event in `tuning_history.cycle_metrics` before the SQLite policy update. The next verified cycle retries pending events using event IDs to prevent double counting.

Initialize demo tables with `POST /analyze`. `POST /orchestrate/run` verifies by default. The dashboard and CLI default to `EXPLAIN` and HypoPG simulation. With `verify=false`, target queries do not execute and the policy does not learn. Check `status`, `verified_count`, `failed_count` and `policy_updated`. A completed measurement can still fail during the policy write.

### History and reporting scope

| Interface | Scope |
| --- | --- |
| `GET /history?limit=100&offset=0` | Descending ID order with `LIMIT/OFFSET`. Page size 1–500, offset ≥ 0. |
| `/anomalies`, `/feedback/summary`, `/root-cause`, `/health-score` | The same latest 200 records. HypoPG error metrics include only index measurements with estimates. |
| `GET /reports/dba?days=7` | Defaults to the last seven days. `until` sets the end. An explicit `since` overrides the start derived from `days`. The ISO 8601 interval is `[since, until)`, defaulting to UTC for naive timestamps. Includes all matching records. JSON by default, Markdown with `format=markdown`. |

The period report averages recorded gain percentages arithmetically and returns `null` for an empty period. Health counters and plans for known templates are current observations. RCA suggests possible causes. The assistant builds its summary from the shared diagnostic window.

### v3.0–v3.6

| Version | Features |
| --- | --- |
| 3.0 | SQLite contextual bandit with UCB1, epsilon-greedy, history warm-start, recommendations and feedback. |
| 3.1 | DBA Assistant uses local evidence. Optional `GEMINI_API_KEY` enables sending only topics and filtered evidence. Local rules handle missing keys or failed requests. |
| 3.2 | Single-cycle CLI and API orchestration, verification and reward logging. |
| 3.3 | Date-range DBA reports, catalog checks for unique keys and bidirectional `EXCEPT ALL` comparisons preserving NULLs and duplicates. |
| 3.4 | Global budget, combined simulation, source separation, three-trial configuration search, action-aware feedback, cycle status and policy recovery. |
| 3.4b | Pagination, shared diagnostics, column alias resolution, outer `ORDER BY` sequence checks and dashboard verification toggle. |
| 3.5 | Index type, column count and budget share enter the bandit context. Workload weight scales latency gain before storage and write penalties. IsolationForest evaluates each eligible observation against the preceding 15–30 measurements for that candidate. |
| 3.6 | Offline dashboard with local Chart.js and CSS, workload collection, latest snapshot summary, index audit, SQL review, report day selector and manual bandit recommendations. Fixed seed, deterministic write sampling and shared DDL generation. |

### Measurement limits

- `setseed(0.42)` stabilizes the random distribution. Dates depend on `current_date`. Temporary tables use a deterministic hash sample of 1,100 rows with 100-row INSERT/UPDATE batches. Hardware, cache and concurrency affect timings.
- Partial, INCLUDE and BRIN candidates require eligible single-table queries. Rewrite comparisons cover the current snapshot. Tied sort keys can produce different row orders. ML detection needs sufficient history inside the selected window.
- Earlier fixed demo runs reported average runtime reductions of 95.5% for Q1–Q5 and about 20% for C1–C5. Earlier planner-only GroupKFold results were R² 0.739 and MAE 6.247 ms. These figures were not remeasured for v3.6.
- **Last local v3.6 run — 101 passed, 1 warning, 0 skipped.** Starlette warned about using httpx with TestClient. The run used PostgreSQL 16, HypoPG, pg_stat_statements and Chrome with external HTTPS blocked. The offline dashboard still requires the local API and database.

<a id="quick-start"></a>

## Quick start / Hızlı başlangıç

Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` before starting Compose. An optional `DATABASE_URL` overrides the CLI/API connection.

Compose öncesinde `.env.example` dosyasını `.env` olarak kopyalayıp `POSTGRES_PASSWORD` değerini belirleyin. Mevcut PostgreSQL biriminde kayıtlı parolayı kullanın. CLI ve API öncelikle `DATABASE_URL` değerini kullanır.

`/health` and the dashboard show planner-only GroupKFold metrics. Older models may lack them. Retrain with `python ml_predictor.py` using an existing dataset.

`/health` ve dashboard yalnızca plan özniteliklerini kullanan modelin GroupKFold sonuçlarını gösterir. Eski modellerde bu metrikler boş gelir. Güncellemek için mevcut veri kümesiyle `python ml_predictor.py` çalıştırın.

Use Python 3.11 and Docker Compose v2 in the directory containing docker-compose.yml. Use a dedicated test database because seeding and verification write data and build indexes.

Python 3.11 ve Docker Compose v2 ile docker-compose.yml dosyasının bulunduğu dizinde çalışın. Veri hazırlama ve doğrulama adımları veri yazdığı ve indeks oluşturduğu için ayrı bir test veritabanı kullanın.

```sh
python -m venv .venv
# PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

python -m pip install -r requirements.txt
docker compose up -d --build
docker compose exec postgres pg_isready -U tuner -d tunerdb
```

Once PostgreSQL accepts connections, run the following commands.
PostgreSQL bağlantı kabul etmeye başladığında aşağıdaki komutları çalıştırın.

```sh
python tuner_cli.py
python tuner_cli.py --verify --full
python budget_optimizer.py --budget-mb 5
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

[Dashboard / Panel](http://127.0.0.1:8000/) · [API / Swagger UI](http://127.0.0.1:8000/docs) · [Health / Durum](http://127.0.0.1:8000/health)

### Experiments / Deneyler

Stop the server with Ctrl+C before running the CLI experiments. The first two commands regenerate the local dataset and model.
Komut satırı deneylerinden önce sunucuyu Ctrl+C ile durdurun. İlk iki komut yerel veri kümesini ve modeli yeniden oluşturur.

```sh
python dataset_builder.py
python ml_predictor.py
python tuner_cli.py --verify --predict
python tuner_cli.py --history --anomalies
python tuner_cli.py --complex

# Run twice with workload in between / İki çalıştırma arasında sorgu çalıştırın
python tuner_cli.py --collect
# Initialize demo tables first / Önce POST /analyze ile demo tablolarını oluşturun
python tuner_cli.py --agent
python tuner_cli.py --agent --warm-start
python tuner_cli.py --agent --strategy epsilon_greedy
python tuner_cli.py --ask "Sağlık puanı nedir?"
python tuner_cli.py --concurrency --workers 4 --iterations 20
python tuner_cli.py --audit
python tuner_cli.py --write-overhead
```

For Optuna, use **POST /tune-config?trials=10** in Swagger UI while the API is running. The API accepts 1–15 trials.
Optuna için API çalışırken Swagger UI üzerinden **POST /tune-config?trials=10** çağrısını yapın. Deneme sayısı 1–15 arasında olabilir.

`docker compose down` stops the database and preserves its volume.
`docker compose down` veritabanını durdurur ve verileri Docker biriminde saklar.

<a id="tests"></a>

## Tests / Testler

For the full suite, export `DATABASE_URL` and `V34_TEST_DSN` in the test process. Use a dedicated PostgreSQL 16 server with HypoPG installed, pg_stat_statements preloaded and permission to create databases and extensions. Missing DSNs or Playwright can cause tests to skip. CI runs pytest on pushes and pull requests.

Tam paket için `DATABASE_URL` ve `V34_TEST_DSN` değişkenlerini test sürecinin ortamına aktarın. HypoPG kurulu, pg_stat_statements önyüklenmiş ayrı bir PostgreSQL 16 sunucusu ve veritabanı ile uzantı oluşturma yetkisi gerekir. Bağlantı değişkenleri veya Playwright eksikse bazı testler atlanabilir. CI, push ve pull request olaylarında pytest çalıştırır.

```sh
python -m pip install playwright
python -m playwright install chromium
python -m pytest -q
```

### Commands / Komutlar

```sh
python tuner_cli.py --orchestrate
python tuner_cli.py --orchestrate --verify --budget-bytes 5242880
python tuner_cli.py --rca
python tuner_cli.py --report > dba.md
python tuner_cli.py --report json > dba.json
python tuner_cli.py --rewrite --cardinality --query "SELECT * FROM orders WHERE EXTRACT(YEAR FROM created_at)=2025 AND LOWER(status)='paid'"
```

| API | English | Türkçe |
| --- | --- | --- |
| `POST /orchestrate/run?verify=false&budget_bytes=5242880` | Simulate one cycle. | Bir döngüyü simüle eder. |
| `POST /analyze/rewrite?cardinality=true` | Send `{"query":"SELECT * FROM orders"}` for advice and row estimates. | Öneri ve satır tahmini için `{"query":"SELECT * FROM orders"}` gönderin. |
| `POST /plan-diff` | Compare JSON plans in `before` and `after`. | `before` ve `after` alanlarındaki JSON planlarını karşılaştırır. |
| `POST /assistant/ask` | Send `{"question":"Health score?"}` for `answer`, `mode` and `evidence`. | `{"question":"Sağlık puanı nedir?"}` gönderildiğinde `answer`, `mode` ve `evidence` döner. |

Review DDL before use. Run `CREATE INDEX CONCURRENTLY` and its rollback command separately in autocommit mode. HypoPG and transactional trials use ordinary index statements.

DDL komutlarını uygulamadan önce inceleyin. `CREATE INDEX CONCURRENTLY` ve geri alma komutunu autocommit modunda ayrı ayrı çalıştırın. HypoPG ve işlem içindeki denemeler normal indeks komutlarını kullanır.
