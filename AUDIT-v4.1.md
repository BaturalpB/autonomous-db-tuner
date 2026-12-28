# v4.1 sonrası yerel denetim

Amaç mevcut sürümün izleme gecikmesini değerlendirmek ve tekrar edilebilir kazanç varsa oturum sözleşmesini koruyarak iyileştirmek. Karşılaştırma noktaları v4.0.9 etiketi ve yerel v4.1.9 ZIP'inin kaynak kopyası. Önceki [sürüm raporu](RELEASE-v4.1.md) ve ZIP değişmeden kalır. Bu denetimde v4.2 geliştirmeleri başlatılmadı.

## Geçmişin kanıt düzeyi

Git'te sekiz tarihsel kayıt bulundu. İlk sürümler kaynak, test tanımları ve sürüm notları üzerinden incelendi. Her tarihsel bağımlılık ortamı yeniden kurulmadı. Test dosyası ve farklı test fonksiyonu adı sayısı parametreli pytest vaka sayısından ayrıdır. Test adı korunması aynı davranışın sınandığını tek başına göstermez.

| Sürüm ve kayıt | Test dosyası / farklı ad | Kanıt ve açık risk |
|---|---:|---|
| 1.0 408b56c | 0 / 0 | Plan analizi, HypoPG ve tahmin altyapısının başlangıcı. tests altında otomatik regresyon kanıtı yok |
| 2.0 b32a6ee | 1 / 3 | Rewrite ve kardinalite kontrolleri ile CI. Her dönüşümün eşdeğerliği varsayılamaz |
| 2.2 772c655 | 3 / 8 | İş yükü, gelişmiş indeksler ve geri bildirim. Demo indeks türlerinin tümü canlı danışmanda üretilmiyor |
| 3.1 b602551 | 6 / 25 | Önceki denetim düzeltmeleri. Güncel hata, izin ve kapatma testleri korunmalı |
| 3.3 73227c1 | 8 / 34 | Kapalı döngü, haftalık raporlar. Bir başarılı döngü uzun dönem politika kanıtı sağlamıyor |
| 3.4–3.8.7 2be0aa4 | 20 / 99 | Bütçe, panel, yeniden doğrulama ve deneyler aynı sürümde toplandı. 166 test, satır %90,91 ve dal %84,16. Dış R² −0,042, üç denemelik varsayılanı artırmaya yeterli kanıt yok |
| 3.9.7 dd318dc | 23 / 120 | 199 test, %91,86 ve %85,27. Tipli girişler, kapasite ve tekrar teslim kontrolü var. SQLite ve PostgreSQL arasında dağıtık atomiklik yok |
| 4.0.9 b045e2f | 24 / 127 | Çoklu hedef ve havuz altyapısı. Eski 22 örnekte 9 doğru, 3 fazla, 19 eksik indeks adayı |

Eski test fonksiyonu adlarının tümü güncel ağaçta mevcut. 3.8.7, 3.9.7, 4.0.9 ve 4.1.9 yerel arşivleri ZIP bütünlük kontrolünü geçti. Tarihsel veriler için [3.8](TECHNICAL-v3.8.md), [3.9](ARCHITECTURE-v3.9.md) ve [4.0](MONITOR-v4.0.md).

## v4.1 iş paketleri

Aşağıdaki test ve kapsam sonuçları korunmuş JUnit ve coverage çıktılarından alındı. P95 değerleri bu denetimde aynı altı kaynak kopyasıyla yeniden ölçüldü. Her satırda iki ayrı sunucu, sunucu başına 120 ölçüm, sıfır hata. A sales, B logistics. Sıra geliştirme sırasıdır.

| Kopya | Paket | Test | Satır / dal (%) | A / B P95 (ms) |
|---|---|---:|---:|---:|
| baseline409 | 4.0.9 | 213 | 92,27 / 86,03 | 30,968 / 31,349 |
| check-410 | 4.1.0 alias ve analiz kapsamı | 232 | 92,28 / 86,06 | 31,645 / 31,885 |
| check-418 | 4.1.8 yetki ve bağlantı kurtarma | 246 | 92,32 / 86,21 | 32,271 / 31,236 |
| check-411 | 4.1.1 geçmiş | 249 | 92,45 / 86,15 | 30,289 / 33,821 |
| check-412 | 4.1.2 delta | 257 | 92,47 / 86,41 | 31,293 / 35,145 |
| clean419 | 4.1.3–7 ve 4.1.9 | 331 | 95,11 / 90,25 | 30,468 / 31,491 |

4.1.1 ve 4.1.2 geliştirme kopyalarında uygulama etiketi 4.1.9-dev. 4.1.3–7 için ayrı yayımlanmış kaynaklar yok. Bu işleri ortak sürümde sınayan kanıtlar aşağıda. Normal rapor ölçümü geçmiş yazma, delta veya HTTP yolunu çağırmadığı için satırlar arası fark bu özelliklerin maliyeti sayılamaz.

* 4.1.3 şemasız adlarda çekimserlik, 4.1.4 etiketli sorgularda 28 doğru, 0 fazla ve 0 eksik yapısal aday. Farklı kaynak oturumları ve görülmeyen nesneler hâlâ risk.
* 4.1.5 eşitlik, aralık ve bileşik anahtar testleri mevcut. İki eski test kimliği aralık desteğiyle değişti. Aynı sorgular [test_v410.py](tests/test_v410.py) içinde artık öneri bekliyor.
* 4.1.6 izole fiziksel deneyde okuma kazancı tekrarlanmıştı. Yazma deneyi tek satır ve commit hariç. Gerçek yazma trafiği ile WAL etkisi 4.2 planında kalıyor.
* 4.1.7 altı adaylı 100 örnekte bağımsız arama ile eşleşme var. Daha büyük kümelerde yaklaşık yöntem optimum garantisi vermiyor. Yanlış boyut tahmini eleme kararını etkileyebilir.

## İzleme gecikmesi ve karar

Önceki 30 örnekte B için +%7,17 görülen P95 farkı 120 örnekte +%0,45 oldu. Tek bir sürümü kalıcı gerilemenin kaynağı olarak belirleyemiyoruz. [MonitorPool.session](monitor_pool.py) içinde dört sabit ayar, ödünç alınan her bağlantıda dört ayrı execute çağrısı gerektiriyordu. Aynı transaction içinde tek sabit metinde göndermek üç istemci-sunucu gidiş dönüşünü kaldırıyor. Sağlık kontrolü, izolasyon, salt okunur işlem, pg_catalog, zaman aşımı ve DISCARD ALL korunuyor. Kullanıcı sorguları birleştirilmiyor.

| Tur ve hedef | 4.0.9 P95 | 4.1.9 P95 | Yeni P95 | Yeni − 4.1.9 | 4.1.9 → yeni P50 |
|---|---:|---:|---:|---:|---:|
| 300 A | 28,297 | 27,147 | 27,967 | +%3,02 | 19,010 → 17,561 |
| 300 B | 27,175 | 28,002 | 27,275 | −%2,60 | 19,529 → 17,697 |
| 600 A | 30,407 | 29,323 | 27,404 | −%6,54 | 19,503 → 17,865 |
| 600 B | 31,687 | 29,822 | 28,722 | −%3,69 | 19,360 → 17,786 |

Tüm süreler ms. İki ayrı doğrulama deneyi ve tarihsel tarama toplam 6.840 ölçüm, sıfır hata. Her rapor için havuz ve katalog dahil, HTTP hariç. Yeni kodun P50 düşüşü dört karşılaştırmada %7,62–9,38. 600 turluk deneyde v4.0.9'a göre P95 düşüşü %9,88 ve %9,36.

Her altı turda dengeli sıra tamamlanıyor. Bu altılı blokları eşleştirerek 5.000 kez yeniden örnekledik. P95 farkının merkezî %95 bootstrap aralıkları 300 turda A [−2,19, +4,71], B [−3,60, +1,45] ms. 600 turda A [−4,54, −0,40], B [−2,90, +0,74] ms. B üzerinde belirsizlik sürüyor. Düzenleme tekrar eden medyan kazancı ve daha az ağ isteği nedeniyle korundu. P95 için her ortamda düşüş garantisi verilemez.

## Son kontrol

Temiz kopyada PostgreSQL 16 ve Chrome ile 332/332 geçti, atlanan yok, 190,13 s. Önceki 331 test kimliği korundu. Yeni [test_pool_settings_on_reuse](tests/test_monitor.py) aynı backend üzerinde izolasyon, salt okunur kip, şema yolu ve iki zaman aşımını denetliyor. Satır 3572/3756 (%95,10), dal 1157/1282 (%90,25). Üç ayrı execute satırı kalktığı için pay ve payda birlikte üç azaldı. Kapsanmayan satır sayısı 184 kaldı. CI eşik kontrolü yerelde geçti. 57 modül, 191 bağlantı, statik döngü yok. Starlette/httpx uyarısı sürüyor. Uzak CI çalıştırılmadı.

~~~powershell
python -m pip check
python -m coverage run -m pytest -q -rs --tb=short --durations=5 --junitxml=results.xml
python -m coverage json
python tools/import_graph.py
~~~

## Tekrar

[Ham süreler ve kaynak özetleri](p95-audit-419.json). [Sürüm deneyindeki](RELEASE-v4.1.md) iki ayrı geçici PostgreSQL 16 kümesi koşullarını kullanın. Aşağıdaki betiği depo kökünün bir üstüne p95_audit.py olarak kaydedin. Çalışma dizini depo kökü. LAB_A ve LAB_B sadece geçici kümeler olmalı. Her komutta yeni kümeler kullanın. pool_trial yerine güncel depo yolu kullanılabilir. clean419 önceki ZIP'ten çıkarılabilir.

~~~powershell
python ../p95_audit.py 120 ../baseline409 ../check-410 ../check-418 ../check-411 ../check-412 ../clean419
python ../p95_audit.py 300 ../baseline409 ../clean419 .
python ../p95_audit.py 600 . ../clean419 ../baseline409
~~~

~~~python
import sys, os, json
from pathlib import Path
from contextlib import ExitStack
sys.path.insert(0,str(Path("tools").resolve()))
from release41 import fixture,engine,summarize
n=int(sys.argv[1])
roots=sys.argv[2:]
assert n% (2*len(roots)) == 0
with ExitStack() as stack:
    clusters=[stack.enter_context(fixture(os.environ["LAB_"+k],schema))
              for k,schema in [("A","sales"),("B","logistics")]]
    assert clusters[0][0]!=clusters[1][0]
    env=dict(os.environ,**{"TEST_READER_"+str(i):x[1] for i,x in enumerate(clusters)})
    runs={r:stack.enter_context(engine(Path(r).resolve(),env)) for r in roots}
    samples={r:[[],[]] for r in roots}
    for i in range(-12,n):
        j=(i//2)%len(roots)
        order=roots[j:]+roots[:j]
        for r in order[::-1 if i%2 else 1]:
            for s,x in zip(samples[r],runs[r](),strict=True):
                if i>=0:s.append(x)
    results={r:[summarize(x) for x in v] for r,v in samples.items()}
    print(json.dumps(results,indent=2))
    assert all(not s["errors"] for t in results.values() for s in t)
~~~

Kaydedilmiş ölçümlerden belirsizlik aralıklarını yeniden üretmek için depo kökünde aşağıdaki kodu çalıştırın.

~~~python
import json, random
from pathlib import Path
data = json.loads(Path("p95-audit-419.json").read_text())
for run in ("compare", "repeat"):
    rows = data[run]
    for old, new in zip(rows["../clean419"], rows["../pool_trial"], strict=True):
        rng = random.Random(419)
        blocks = len(old["samples"]) // 6
        def p95(row, ids):
            return sorted(row["samples"][i] for i in ids)[len(ids)*95//100-1]
        differences = []
        for _ in range(5000):
            ids = [6*i+j for i in rng.choices(range(blocks), k=blocks) for j in range(6)]
            differences.append(p95(new, ids) - p95(old, ids))
        differences.sort()
        print(run, differences[124], differences[4874])
~~~

Kontrol sorusu — 600 ölçümde sıralanmış 570. örnek P95 olur. Medyan düşerken bu örneğin daha yavaş olması mümkün mü? Evet, seyrek beklemeler dağılımın üst ucunu ayrı etkileyebilir.
