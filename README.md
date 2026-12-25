# Autonomous DB Tuner · v3.3

## v3.3

`GET /reports/dba?days=7` varsayılan olarak son haftayı kapsar. ISO 8601 ile
`since` dahil, `until` hariçtir. Saat dilimi belirtilmezse UTC kullanılır.
Sağlık sayaçları ve planlar günceldir. `/history` son 100 kaydı döndürür.
Rewrite ölçümü öncesinde aynı veri anında çift yönlü `EXCEPT ALL` uygulanır.

## v3.2

`python tuner_cli.py --orchestrate --verify --budget-bytes 5242880`

`POST /orchestrate/run?verify=true&budget_bytes=5242880`

Demo tablolarını önce `POST /analyze` ile hazırlayın. CLI, `--verify` olmadan
yalnızca analiz ve simülasyon yapar. API varsayılan olarak doğrulama yapar.
Deneme işlemleri geri alınır. Ödül ve ölçümler `tuning_history.cycle_metrics` alanına yazılır.

## v3.1 — DBA Assistant

Dashboard üzerinden soru sorun veya aşağıdaki komutları kullanın.

```bash
python tuner_cli.py --ask "Başarı oranı ve MAE nedir?"
curl -X POST http://localhost:8000/assistant/ask -H "Content-Type: application/json" -d '{"question":"Son olayların olası nedenleri neler?"}'
```

Yanıt JSON olarak `answer`, `mode` ve `evidence` alanlarını içerir.
Sağlık puanı, son 200 doğrulamadaki INCIDENT kayıtları, tahmin hatası,
başarı oranı, son ölçüm için bandit önerisi ve güncel DBA raporu kullanılır.
Öneriler otomatik uygulanmaz.

`GEMINI_API_KEY` boşsa veya Gemini isteği başarısız olursa yerel kurallar
çalışır (`fallback`). Anahtarı ortamda veya yerel `.env` dosyasında tanımlarsanız
Gemini'ye yalnızca yerelde belirlenen soru konuları ve filtrelenmiş kanıtlar
gider (`llm`). Ham soru, SQL ve bağlantı bilgileri gönderilmez.
PostgreSQL erişilemezse asistan kanıt eksikliğini bildirir.

## v2.0 özellikleri

| Özellik | Kullanım |
| --- | --- |
| Query Rewrite | `--rewrite` veya `POST /analyze/rewrite` ile SELECT *, yıl filtresi, LIKE, OFFSET ve NOT IN denetimi. Uygun yıl filtrelerinde gerçek süre karşılaştırması. |
| Cardinality Estimation | `--cardinality` tahmini ve gerçek satır sayılarını karşılaştırır. En az 10 kat ve 1.000 satır farkında istatistik önerir. |
| Expression Index | `LOWER(col)` eşitlikleri için ifadeyi kullanan indeks önerisi. |
| Database Health Score | `GET /health-score` sorgu, indeks, kilit, depolama ve bakım puanlarının eşit ağırlıklı ortalamasını ve gerekçelerini verir. |
| Query Plan Diff Viewer | Dashboard veya `POST /plan-diff` ile iki JSON planını `before` ve `after` alanlarında gönderin. Ağaç, tarama ve maliyet değişimlerini karşılaştırın. |
| Root Cause Analysis | `GET /root-cause` veya `--rca` ile olay zaman çizelgesi, aynı sorgu ve indeksin önceki ölçüm kimliği, kanıtlar ve olası nedenler. |
| DBA Report | `GET /reports/dba` JSON döndürür. Markdown için `?format=markdown` ekleyin. İki biçim dashboard üzerinden indirilebilir. |
| GitHub Actions CI | Push ve pull request üzerinde Python 3.11 ile `python -m pytest -q` çalışır. Birim testleri PostgreSQL gerektirmez. |

```bash
python tuner_cli.py --rca
python tuner_cli.py --report > dba.md
python tuner_cli.py --report json > dba.json
```

Raporlar son 200 doğrulamayı kullanır. Sorgu sayısı benzersiz şablonları, ortalama kazanç tüm ölçümlerin yüzde kazançlarının aritmetik ortalamasını gösterir. Geçmiş boşsa kazanç JSON'da `null` olur. Bulgular anomali uyarılarını, güncel sorgu ve plan bulgularını ve puan kaybeden sağlık göstergelerini kapsar.

Her kayıtlı Q1–Q5 ve C1–C5 şablonu rapor başına en fazla bir kez, salt okunur işlemde 4 MB work_mem ve 1,2 saniye sorgu sınırıyla incelenir. Geçmişteki serbest SQL çalıştırılmaz. Güncel planlar geçmiş olaylarla aynı koşullarda alınmamış olabilir. Analiz eksikleri raporda ayrıca gösterilir.

### Rewrite & cardinality

```bash
python tuner_cli.py --rewrite --cardinality --query "SELECT * FROM orders WHERE EXTRACT(YEAR FROM created_at)=2025 AND LOWER(status)='paid'"
```

`POST /analyze/rewrite?cardinality=true` accepts `{"query":"SELECT * FROM orders"}`.
Without `--query`, the CLI uses Q1-Q5. Execution requires existing tuner_v03 demo tables.
Only supported SELECTs run in read-only transactions. Index and statistics commands are suggestions.
A zero row count against a positive count yields `ratio=null` and `unbounded=true`.


**PostgreSQL 16 · HypoPG · SQLGlot · XGBoost · Optuna · FastAPI**

[English](#english) | [Türkçe](#türkçe) | [Quick start / Hızlı başlangıç](#quick-start)

## English

Autonomous DB Tuner recommends composite indexes for a PostgreSQL commerce workload. It compares hypothetical plans, measures real execution times and shows how much storage and write overhead each optimization may cost.

### Benchmark highlights

| Result | Interpretation |
| --- | --- |
| **95.5% average gain** | Mean verified runtime reduction across five fixed demo queries (Q1–Q5). The complex set (C1–C5) averages about 20% gain. Both benchmarks use fixed demo queries. The collector separately captures real `pg_stat_statements` snapshots and computes interval deltas. Results depend on data distribution, hardware and cache state. |
| **R² 0.739 · MAE 6.247 ms** | Planner-only runtime model, evaluated with GroupKFold using only features available before execution. |
| **R² 0.704 · MAE 7.028 ms** | Full-model XGBoost runtime prediction (includes execution counters) on 1,000 observations. Five-fold GroupKFold keeps each query template entirely in training or validation within a fold. |
| **5 MB default budget** | A 0/1 knapsack solver maximizes the sum of estimated planner cost reductions within the index size limit. Combined indexes can interact, so verify the selected set. |

### Architecture and features · v0.1–v0.10

The CLI and FastAPI dashboard share a PostgreSQL analysis pipeline. The table follows the flow of a tuning run across the ten development releases.

| Stage | Implementation |
| --- | --- |
| Workload | [Seed data](schema_seed.py) and replay commerce queries with pg_stat_statements enabled. Use --full for 100,000 order items. |
| Candidate selection | [SQLGlot analysis](analyzer.py) puts equality filters first when building composite keys from predicates and ordering columns. |
| Simulation and verification | [HypoPG](simulator.py) compares EXPLAIN costs without building indexes. Verification builds real indexes in rollback transactions and measures elapsed time. |
| Prediction | [Collect plan metrics](dataset_builder.py), then [compare models](ml_predictor.py) using random and grouped validation. Rank linear regression, random forest and XGBoost by grouped MAE, breaking ties with RMSE. |
| Monitoring | [Store verification runs](history.py) and [flag anomalies](anomaly.py) against recent measurements for the same query and index. The [dashboard](templates/dashboard.html) exposes results through [FastAPI](api.py). |
| Load testing | Replay [joins, CTEs and aggregates](complex_workload.py) with [1–8 workers](concurrency_bench.py). Compare throughput, mean latency, p95 and p99 before and after indexing. |
| Storage and configuration | [Select indexes](budget_optimizer.py) under a storage cap. [Optuna](config_tuner.py) tests work_mem, random_page_cost and effective_cache_size with transaction-local settings. |
| Write cost and safety | [Measure INSERT and UPDATE overhead](write_overhead.py) on temporary copies. [Audit suggestions](index_auditor.py) require manual review. The [DDL helper](safety.py) generates paired CREATE and DROP INDEX CONCURRENTLY statements for separate execution in autocommit mode. |

## Türkçe

Autonomous DB Tuner, PostgreSQL üzerinde e-ticaret sorgularına uygun bileşik indeksler önerir. Okuma süresindeki kazancı depolama ihtiyacı ve yazma maliyetiyle birlikte değerlendirmenizi sağlar.

### Öne çıkan sonuçlar

- **%95,5**, beş sabit demo sorgusunun (Q1–Q5) doğrulama sırasında ölçülen süre kazançlarının aritmetik ortalamasıdır. Karmaşık sorgularda (C1–C5) ortalama kazanç yaklaşık %20’dir. Her iki ölçüm de sabit demo sorgularına dayanır. Collector ayrıca gerçek `pg_stat_statements` snapshot verilerini toplar ve aralık deltalarını hesaplar. Veri dağılımı, donanım ve önbellek durumu sonucu etkileyebilir.
- Yalnızca planlayıcı verilerini kullanan modelin GroupKFold sonuçları **R² 0,739 ve MAE 6,247 ms**.
- Çalışma zamanı sayaçlarını kullanan tam XGBoost modeli, 1.000 gözlem üzerinde beş katlı GroupKFold doğrulamasında **R² 0,704 ve MAE 7,028 ms** elde etti. Her turda aynı sorgu şablonuna ait örnekler tek grupta tutuldu.
- 0/1 Knapsack algoritması, varsayılan **5 MB** sınırı içinde tahmini plan maliyetini toplamda en çok düşüren indeksleri seçer. İndeksler birbirini etkileyebildiği için seçilen kümenin performansı ayrıca ölçülmelidir.

### Mimari ve özellikler · v0.1–v0.10

Komut satırı ve FastAPI paneli aynı analiz akışını kullanır.

1. **İş yükü ve analiz** — Örnek e-ticaret verileri oluşturulur ve sorgular pg_stat_statements etkin bir ortamda çalıştırılır. SQLGlot, filtre ve sıralama sütunlarından bileşik indeksler önerirken eşitlik koşullarına öncelik verir.
2. **Simülasyon ve doğrulama** — HypoPG, varsayımsal indekslerle EXPLAIN maliyetlerini karşılaştırır. Doğrulama sırasında gerçek indeksler oluşturulur, süreler ölçülür ve işlem geri alınır.
3. **Süre tahmini** — Plan metrikleriyle doğrusal regresyon, rastgele orman ve XGBoost eğitilir. Rastgele ve şablon bazlı doğrulama sonuçları raporlanır. Model seçiminde önce gruplu MAE, eşitlik durumunda RMSE kullanılır.
4. **İzleme ve yük testi** — Panel, doğrulama geçmişini ve gecikme uyarılarını gösterir. JOIN, CTE ve toplama içeren raporlar 1–8 işçiyle çalıştırılır. Saniyedeki işlem sayısı, ortalama süre, p95 ve p99 karşılaştırılır.
5. **Bütçe ve ayarlar** — İndeks seçimi boyut sınırını gözetir. Optuna, work_mem, random_page_cost ve effective_cache_size değerlerini yalnızca ilgili işlem boyunca değiştirerek dener.
6. **Yazma maliyeti ve güvenlik** — INSERT ve UPDATE maliyetleri geçici tablo kopyalarında ölçülür. İndeks silme önerileri kullanıcı incelemesine sunulur. Güvenlik katmanı, otomatik işlem onayı modunda ayrı ayrı çalıştırılacak CREATE INDEX CONCURRENTLY ve geri alma komutlarını üretir.

<a id="quick-start"></a>

## Quick start / Hızlı başlangıç

Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` before starting Compose. An optional `DATABASE_URL` overrides the CLI/API connection.

Compose öncesinde `.env.example` dosyasını `.env` olarak kopyalayıp `POSTGRES_PASSWORD` değerini belirleyin. Mevcut PostgreSQL biriminde kayıtlı parolayı kullanın. CLI ve API öncelikle `DATABASE_URL` değerini kullanır.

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
python -m pytest -q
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
