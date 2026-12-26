# v3.8 ölçüm ve denetim raporu

[Ham sonuçlar](audit-v38.json) her turun ölçümlerini, sunucu sürümünü, veri seti özetini ve model skorlarını içerir.

## Deney

PostgreSQL 16.16, Python 3.11.3 ve yerel Compose ortamında üç tur çalıştırıldı.
Her fazda dört bağımsız bağlantı C1–C5 sorgularını dönüşümlü olarak 50 kez çalıştırdı.
Faz başına 200, toplam 1.200 ölçüm alındı. Her sorgu bir autocommit işlemi.
Her fazdan önce sorgular bir bağlantıda ısıtıldı. Süreler istemcide sonuçların alınmasını içerir.
Yüzdelikler her fazda en yakın üst sıradan alındı. Tabloda üç turun medyanı yer alıyor.

| Ölçüm | Başlangıç | Aday indekslerle | Değişim |
|---|---:|---:|---:|
| TPS | 52,95 | 62,75 | +%18,5 |
| Ortalama (ms) | 73,13 | 62,71 | −%14,3 |
| P50 (ms) | 35,36 | 25,11 | −%29,0 |
| P95 (ms) | 250,74 | 227,58 | −%9,2 |
| P99 (ms) | 292,93 | 268,35 | −%8,4 |
| Konteyner CPU süresi (sn) | 7,38 | 6,27 | −%15,0 |
| Faz sonu bellek (MiB) | 215,0 | 222,7 | +7,7 MiB |

Her turda TPS arttı. Karşılaştırma analizörün tüm temel aday indekslerini birlikte dener.
Bandit kararlarını, bütçeli seçimi, indeks oluşturma süresini ve yazma maliyetini ölçmez.
Sıra sabit olduğu için önbellek etkisi olabilir. P99 faz başına birkaç gözleme duyarlıdır.
Konteynerin cgroup v2 sayaçları diğer oturumları ve ölçüm ek yükünü de içerebilir.
Bellek anlık ölçülür. Medyan blok okuma ve yazma farkı 0 bayttır. Bu koşuda fiziksel disk
tasarrufu ölçülemedi. Kalıcı bir kazanç iddiası için karışık okuma/yazma yükü ve daha uzun test gerekir.

## ML doğrulaması

Mevcut 1.000 satırlık CSV üzerinde beş katlı GroupKFold tekrarlandı.
Şablonlar eğitim ve doğrulama arasında ayrıldı. Çalışma zamanı sayaçlarını içeren
XGBoost için MAE 7,028 ms ve R² 0,704 çıktı. Yalnızca plan özellikleri kullanan
modelde MAE 6,247 ms ve R² 0,739 ile önceki sonuç tekrarlandı.
Aynı veriyle model seçimi yapıldığından bağımsız dış doğrulama hâlâ gerekli.

## Tekrar çalıştırma

Proje kökünde sanal ortamı etkinleştirin. Yerel Compose sunucusu, Docker erişimi,
.env içinde POSTGRES_PASSWORD ve geçici veritabanı oluşturma yetkisi gerekir.
Komut her çalıştırmada yeni bir veritabanı açar ve sonunda kaldırır.
ML seçeneği için data/query_metrics.csv gerekir. Kayıtlı model değiştirilmez.

~~~sh
python audit_benchmark.py --repeats 3 --workers 4 --iterations 50 --ml --output audit-results.json
~~~

CSV yoksa --ml seçeneğini kaldırın. Tam testler için README içindeki iki test bağlantı
değişkenini ve Playwright ortamını hazırlayın. Kurulu Chrome kullanıyorsanız
TUNER_BROWSER_CHANNEL değerini chrome olarak ayarlayın.

~~~sh
python -m pip install coverage==7.18.0
python -m coverage run -m pytest -q -rs
python -m coverage report
~~~

## Açık bulgular

- Orchestrator üç yapılandırma denemesi yapıyor. Optuna beş başlangıç denemesi
  beklediği için bu akışta TPE öğrenmesine geçilemiyor. Değişiklik öncesinde
  farklı deneme bütçelerinin süre ve kazançlarını karşılaştırın.
- Sorgu şablonları sabit ve tarihler çalıştırma gününe bağlı. Ayrı bir iş yükünde
  aynı deneyi tekrarlamak genelleme için öncelikli.
- Starlette TestClient, httpx kullanımı için kullanım dışı kalma uyarısı veriyor.
  Bağımlılık güncellemesini panel testleriyle birlikte doğrulayın.

## Test sonucu

Tek koşuda 116 test geçti, 0 test atlandı, 1 uyarı alındı. Süre 105,51 saniye.
Test dosyaları hariç 2.211 çalıştırılabilir Python satırının 1.849'una ulaşıldı (%84).
Veri seti üreticisi %80, ML modülü %83 kapsamda. Sonraki test öncelikleri
tuner_cli.py (%17) ve complex_workload.py (%31). Bu ölçüm satır kapsamıdır.
