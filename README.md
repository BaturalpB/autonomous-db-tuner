# Autonomous DB Tuner · v1.0

**PostgreSQL 16 · HypoPG · SQLGlot · XGBoost · Optuna · FastAPI**

[English](#english) | [Türkçe](#türkçe) | [Quick start / Hızlı başlangıç](#quick-start)

## English

Autonomous DB Tuner recommends composite indexes for a PostgreSQL commerce workload. It compares hypothetical plans, measures real execution times and shows how much storage and write overhead each optimization may cost.

### Benchmark highlights

| Result | Interpretation |
| --- | --- |
| **95.5% average gain** | Reported reduction in query execution time on the sample workload. Results depend on data distribution, hardware and cache state. |
| **R² 0.704 · MAE 7.028 ms** | XGBoost runtime prediction on 1,000 observations. Five-fold GroupKFold keeps each query template entirely in training or validation within a fold. |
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

- Örnek iş yükünde sorgu süreleri **ortalama %95,5 kısaldı**. Veri dağılımı, donanım ve önbellek durumu sonucu etkileyebilir.
- XGBoost, 1.000 gözlem üzerinde beş katlı GroupKFold doğrulamasında **R² 0,704 ve MAE 7,028 ms** elde etti. Her turda aynı sorgu şablonuna ait örnekler tek grupta tutuldu.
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

Use Python 3.11 and Docker Compose v2 in the directory containing docker-compose.yml. Use a dedicated test database because seeding and verification write data and build indexes.

Python 3.11 ve Docker Compose v2 ile docker-compose.yml dosyasının bulunduğu dizinde çalışın. Veri hazırlama ve doğrulama adımları veri yazdığı ve indeks oluşturduğu için ayrı bir test veritabanı kullanın.

```sh
python -m venv .venv
# PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

python -m pip install -r requirements.txt pytest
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
python tuner_cli.py --concurrency --workers 4 --iterations 20
python tuner_cli.py --audit
python tuner_cli.py --write-overhead
```

For Optuna, use **POST /tune-config?trials=10** in Swagger UI while the API is running. The API accepts 1–15 trials.  
Optuna için API çalışırken Swagger UI üzerinden **POST /tune-config?trials=10** çağrısını yapın. Deneme sayısı 1–15 arasında olabilir.

`docker compose down` stops the database and preserves its volume.  
`docker compose down` veritabanını durdurur ve verileri Docker biriminde saklar.
