# v4.5.9 · Model ve politika karar raporu

[Ön kayıt](PROTOCOL-v4.5.md) · [Kilit](evidence45/lock.json) · [Ölçüm](evidence45/test.json) · [Sonuçlar](evidence45/report.json) · [Ek analiz](evidence45/breakdown.json) · [v4.6](ROADMAP-v4.6.md)

Referans v4.4.19, `dcd86fda13986c566ba6fe906e6e5934a79e3441`. Kabul sözleşmesi `1ae6efa`, model, politika ve test tasarımı kilidi `6dbc26f`. Yeni değerlendirme araçları çevrimdışı çalışır. İzleyicinin veri tabanı izinleri, üretimdeki sorgu sıralaması ve indeks uygulama davranışı aynı kaldı.

**Karar.** Dört ailede model, toplamda tahmin ve plan maliyetine göre sıralama koşulları geçti. Üç indeksli grupta önceki gözleme dönüldü. En yüksek ödülü alan UCB1'in güven aralığı üstünlüğü doğrulamadı. Öğrenen politika deneysel kaldı. 300 kararın hiçbirinde uygulama ya da operatöre indeks önerisi açılmadı.

## 4.5.0–2 · Kararın birimi ve ölçüm düzeni

[Üretici](tools/workload45.py) → [ayrım denetimi](tools/evaluate45.py) → [geliştirme verisi](evidence45/development.json). Dört sentetik profil dar satır, geniş satır, toplu okuma ve yoğun ekleme. Her profilde tablo satırı, veri genişliği, koşul seçiciliği ve çağrı ağırlıkları değişiyor. Profil başına sırasıyla 1, 12, 2 ve 300 yazılan satır/okuma varsayıldı.

| Bölüm | Zaman blokları | Ayrı şema | Normalize şablon | Karar | Kullanım |
|---|---|---:|---:|---:|---|
| Eğitim | 0–2 | 4 | 25 | 300 | Model ve politika öğrenimi |
| Seçim | 3–4 | 4 | 25 | 200 | MAE ve ödülle seçim |
| Son test | 5–7 | 4 | 25 | 300 | Dondurulmuş yöntemler |

- 514 geçmiş normalize şablona ve diğer bölümlere karşı çakışma kontrolü yapıldı. Şema adları çıkarılır, sabitler yer tutucuya çevrilir. Kimlik hedef soyu, şema, sürüm, zaman, şablon ve sütunlardan türetilir. Her bölümdeki gerçek şemalar ayrı ancak tablo tasarımları benzer. SUM, MAX ve AVG bölümden bölüme değişir. Beş sorgu ailesi ve beş ifade türü tekrar eder. 300 karar, 25 yapının 12 hücredeki ölçümleridir. 300 bağımsız SQL ailesi veya üç takvim dönemi anlamına gelmez.
- Her hücrede önceki gözlem, plan ve HypoPG maliyeti elde edilir. Sonra gerçek indekslerle ve indekssiz durumda ölçüm alınır. Sıra hücreler arasında ters çevrilir. EXPLAIN ANALYZE için bir ısınma, okumada üç ve 32 satırlık INSERT işleminde beş tekrarın medyanı kullanılır. PostgreSQL 16 üzerinde dış işlem hücreyi, iç kayıt noktaları deneysel indeksleri ve eklemeleri geri alır. Oluşturma zamanı ve yazma örneği aynı hücre ve tasarımdaki sorgular arasında ortaktır.
- Tek indeksli 240 karar × 2 ve üç ayrı tek sütunlu indeks içeren 60 karar × 8 ile **960 sorgu ve tasarım ölçümü** elde edildi. Ana karar bütün tasarımı seçmek veya hiç seçmemek. Diğer alt kümeler kayıp analizi için tutuldu. Üç indeksli tasarım tek bir birleşik anahtardan farklıdır.
- Danışmanın uygun zaman toplamı 133.312,09 ms, örneklenen ve aday bulunabilen toplam aynı. Tam çözümlenen 240/300 ve 100.192,63 ms, sırasıyla %80 ve %75,16. Bu süreler gerçek ölçüm × sentetik çağrı sayısıdır. `ORDER BY value` takma adını içeren 60 sorguda filtre anahtarı bulunuyor, çözümleme kısmi kalıyor. Bu 60 sorgu dışarı atılmadı. Sabit laboratuvar tasarımının bulunamadığı durumda deney durur. Genel bir saha kapsamı iddiası yok.
- Soğuk SQL analiz medyanı 1,402 ms, önbellekli analiz 0,034 ms ve planlama 13,151 ms. Ortak soğuk analiz ile planlamanın **ortalaması** 17,868 ms/karar. İki maliyet planı kullanıldı, sınır 96. Sürüm ve bütçe her kararda kilit özeti ile bağlı. v4.4 sınıf katsayıları sabit, eşleşmeyen alan hesabı ham tahminle devam ediyor. En yüksek ölçülen alan 450.560 bayt, sınır 5.242.880 bayt. Sınır yakınındaki aritmetik ve taşma ayrıca birim testinde.

## 4.5.3–4 · Tahmin doğruluğu

[learning45.py](learning45.py) içindeki `design` ilk 12 plan özelliğine tablo satır sayısını, ifade genişliğini ve işlem türüne göre tahmini işlenecek baytları ekler. Gerçek süre, fiziksel boyut ve yazma sayacı modele verilmez. Önceki süre bağımsız bir kıyas değeridir. Eski [planner_eval.fit](planner_eval.py) aynı eğitim ve seçim kayıtlarında yeniden eğitildi ve v4.4.19 arşiv kopyasıyla aynı sonuç doğrulandı. Maliyet dönüşümü eğitimde sıfır kesişimli en küçük kareler ile 0,0145383 ms/maliyet birimi. Seçimde yeni Random Forest 0,4485 ms ile Ridge'in 0,5809 ms hatasını geçti. Testte tekrar seçim yapılmadı.

| Yöntem | MAE ms | RMSE ms | R² | Hücre başına ilk 5'in süre payı | Toplu ilk 60 |
|---|---:|---:|---:|---:|---:|
| Eğitim medyanı | 4,7431 | 11,6944 | −0,1548 | %10,39 | %7,52 |
| Dönüştürülmüş plan maliyeti | 6,2879 | 10,4819 | 0,0722 | %30,65 | %32,26 |
| v4.4.19 modeli | 1,7615 | 3,7156 | 0,8834 | %72,27 | %73,05 |
| Ridge | 4,1959 | 4,2402 | 0,8482 | %73,62 | %75,69 |
| Seçilen Random Forest | 0,4738 | 1,0842 | 0,9901 | %73,51 | %75,66 |
| Önceki gözlem | 0,4707 | 0,9468 | 0,9924 | %73,59 | %75,62 |
| Gerçeği bilen sıralama | — | — | — | %73,66 | %75,83 |

MAE medyana göre %90,01 ve eski modele göre %73,10 azaldı. Birim, sorgu çalıştırma başına mutlak tahmin hatası. Bu değer sorguların hızlanma yüzdesini ölçmez. Önceki gözlem aynı yapıya sahip kısa aralıklı ölçümlerde çok güçlü. Yeni bir sorguda böyle bir referans bulunmayabilir. Ridge mutlak süre tahmininde zayıflarken sıralamada güçlü kalabiliyor. Bunun nedeni ortak bir sapmanın göreli sırayı koruyabilmesi.

| Aile, her birinde 60 karar | Medyan MAE | v4.4.19 MAE | Yeni MAE | Yeni R² | Sonuç |
|---|---:|---:|---:|---:|---|
| Filtre | 5,0419 | 1,9059 | 0,4088 | 0,9944 | Geçti |
| Gruplama | 6,5615 | 2,3862 | 0,6709 | 0,9855 | Geçti |
| JOIN | 5,7153 | 2,0690 | 0,6451 | 0,9888 | Geçti |
| Sıralama | 5,9486 | 2,3103 | 0,5061 | 0,9928 | Geçti |
| Üç indeks | 0,4480 | 0,1361 | 0,1380 | −0,0773 | Önceki gözlem |

Üç indeksli ailede medyan koşulu yalnız başına yeterli olsaydı gerileme gözden kaçardı. Ayrıca bir JOIN için plan maliyeti 689,47 ile eğitim üst sınırı 689,46'yı geçti. Bu yüzden 239 kararda model, 61 kararda gözlem kaynağı seçildi. Gözlem de yoksa plan sırası korunur. Bu geri çekilme kuralıyla sonradan hesaplanan MAE 0,4935 ms oldu. Aile seçimi bu test sonuçlarını kullandığı için bu birleşik yönlendirme yeni bir bağımsız test gerektirir.

## 4.5.5 · Sıralama ve ek duyarlılık analizi

Her hücrede çağrı × tahmini ms ile ilk 5 sorguyu seç. Seçilenlerin çağrı × gerçek ms toplamını hücrenin gerçek toplamına böl. 12 oranın ortalaması birincil sonuçtur. Aynı hücrelerin farkları üzerinden dört şema ve üç zaman ekseni ayrı ayrı yerine koyarak 2.000 kez örneklendi. Tohum 4505. Şema ve profil bire bir eşleştiği için iki etkileri ayrı yorumlayamayız.

- Plan maliyetine karşı **+42,86 yüzde puan**, %95 aralık **[+26,01, +61,49]**. +2 puan ve pozitif alt sınır geçti.
- Ek analizde v4.4.19'a karşı +1,24 puan [+0,29, +2,93], gözleme karşı −0,08 puan [−0,31, 0,00]. Planla kıyaslanan kazanç eski modelle kıyaslanınca küçülüyor.
- Düzenli ifade işlemi tek başına sürenin %48,16'sını kapsıyor. Bu 60 karar çıkarıldığında kalan 240 kararın MAE değeri eski modelde 1,438 ms ve yeni modelde 0,363 ms. Bu sonradan yapılan duyarlılık kontrolü model veya eşik değiştirmedi.

## 4.5.6–7 · İndeks seçimi

[policy45.py](policy45.py) → `train` → `decide` → `replay`. Her bağlam aday sütunları, en az %50 maliyet azalması ve okuma başına en az 32 yazma ayrımlarından oluşur. UCB1 deneme sayısı az olan eylemleri keşif terimiyle destekler. Epsilon-greedy eğitimde %10 olasılıkla rastgele eylem seçer. Her iki yöntemde ilk iki deneme iki kolu tanır. Sadece seçilen eylemin geri bildirimi öğrenilir. Seçim ve son testte keşif ve güncelleme kapalıdır. Seçim ödülleri UCB1 için 0,14039 ve epsilon-greedy için 0,05206. Sonuçlar 17, 43, 89, 137 ve 211 tohumları için karar başına ortalandı. UCB1 deterministik olduğundan beş çalışması aynı.

Ödülde C varsayılan okuma sayısı, W okuma başına yazılan satır. Okumalar ms, yazma süresi 32 satırlık INSERT başına ms. Alan için 1 MiB başına 1 ms varsayımsal ceza kullanıldı.

```text
okuma kazancı = C × (indekssiz süre − indeksli süre)
yazma farkı   = C × W × (indeksli yazma − indekssiz yazma) / 32
net           = okuma kazancı − yazma farkı − kurulum ms − alan cezası
ödül          = sınırla(net / (C × indekssiz süre), −1, +1)
```

Politikalar için ortak soğuk analiz ve planlama gideri eylem farkında birbirini götürür. Tablonun son sütununda bu gider her yöntemden bir kez düşülür. Eylemsizlik de bu karşılaştırmada analizden geçer. Hiç analiz başlatmama durumunun maliyeti sıfır kabul edilirse **tüm yöntemlerin** ortalama neti ekside kaldı. Kurulum süresi istemci duvar saati, yürütme süreleri sunucu ölçümüdür. Bu hesap bir maliyet modelidir. Eşzamanlı üretim trafiğinde gözlenmiş net gecikme değildir.

| Yöntem | İndeks seçimi / 300 | Ödül | İki eylemde ortalama pişmanlık | Ortak gider dahil ms/karar |
|---|---:|---:|---:|---:|
| Eylemsizlik | 0 | 0,00000 | 0,19102 | −17,87 |
| Rastgele | 141–160 | 0,03128 | 0,15974 | −19,21 |
| Sabit öncelik | 300 | 0,06036 | 0,13065 | −19,31 |
| v4.4.19 seçici kuralı | 130 | 0,05248 | 0,13854 | −12,08 |
| UCB1 | 196 | 0,13291 | 0,05811 | −7,69 |
| Epsilon-greedy | 0–224 | 0,05474 | 0,13628 | −15,00 |

Seçici kuralın eski uygunluk koşulu ve eğitim desteği yeni ödülle tekrar hesaplandı. Sabit öncelik uygulanabilir tasarımı seçer. Kuralların gözlenen eski deney puanları bu tabloya taşınmadı. Pişmanlık = ölçülen iki ödülün en iyisi − seçilen ödül. Ölçüm eksikliğinde tam pişmanlık üretilmez ve eksik laboratuvar dosyası reddedilir.

### Bir kararın anatomisi

[Son veri](evidence45/test.json) içindeki `0fb72e55` ile başlayan kayıtta 100 çağrı, okuma başına bir yazma ve %64,95 plan kazancı var. Üç indeksle okuma 0,486 ms'den 0,112 ms'ye indi. Toplam 37,4 ms tasarruf, 42,899 ms kurulum, 0,303 ms ek yazma ve 0,250 ms alan cezası ile yaklaşık **−6,05 ms**. Tek başına b indeksi 0,233 ms okuma, 16,792 ms kurulum, 0,284 ms yazma farkı ve 0,078 ms alan karşılığında **+8,15 ms** sağlar. İki eylemli bir ajan bu seçeneği göremez.

60 üçlü kararda en iyi seçenek 15 kez hiçbiri, 39 kez tek ve 6 kez iki indeks oldu. Üçü birlikte hiç kazanmadı. Sekiz seçenekli en iyi sonuç ile iki seçenekli en iyi sonuç arasındaki ortalama ödül kaybı **0,21394**. Üçlü tasarımları ölçmüş olmak, güçlü üçlü sinerjinin gösterildiği anlamına gelmez. Önceki sürümün ayrı portföy arama testi korunuyor.

## 4.5.8–9 · Güven aralığı, kayma ve ret

| Profil | Sabit öncelik | Seçici kural | UCB1 |
|---|---:|---:|---:|
| Dar satır | 0,1372 | 0,0944 | 0,1625 |
| Geniş satır | 0,1987 | 0,1867 | 0,1964 |
| Toplu okuma | 0,2780 | 0,1944 | 0,2419 |
| Yoğun ekleme | −0,3725 | −0,2656 | −0,0692 |

En güçlü güvenli referans sabit öncelik. UCB1 farkı +0,07255 ve %95 aralık [−0,03089, +0,22692]. Yoğun eklemede ciddi zarar azalıyor ancak eylemsizlikten kötü. Toplu okumada sabit öncelik daha yüksek. Profil bileşimi değişince farkın işareti değişebiliyor. Güvenlik bütçesi ihlali sıfır, üstünlük koşulu başarısız. **Politika deneysel kalır**. Bu testte kazananı yeniden seçmek veya eşikleri değiştirmek yok.

Her kolda en az dört gözlem yoksa, bağlam bilinmiyorsa veya alan, yazma ya da plan kazancı eğitim aralığının dışına taşıyorsa öğrenen yöntem işlemden vazgeçer. UCB1'de 15 ayrı kararda destek yetersizdi. Beş tohumda görülen 75 kayıt bu 15 karardır. [Testler](tests/test_learning45.py) 301 yazma, 97 plan, fiziksel boyut aşımı, eksik karşı olgusal sonuç ve veri sızıntısı girişimlerini kapsıyor. Kayma kontrolü tekil özellik aralıklarına bakar. Ortak dağılım veya gizli iş yükü değişimini tümüyle yakalayamaz.

Yeni deney SQL analizinin %100 genel doğruluğunu, sürekli karma yük performansını, WAL etkisini veya saha güvenliğini kanıtlamaz. [v4.3 fiziksel kontrolleri](RELEASE-v4.3.md) korunur. Pilot ve kalıcı DDL açılmadı. Bu deneyden sonra üç veri bölümü de ileriki çalışmalar için geliştirme kanıtıdır.

## Yeniden üretim ve denetim

Referans ortam Windows, Python 3.11.3, scikit-learn 1.9.1, NumPy 2.4.6, SciPy 1.17.1, sqlglot 30.41.0 ve psycopg 3.3.11. Dondurulmuş tam tekrar karşılaştırması aynı ortamı gerektirir. Farklı sayısal kütüphane derlemeleriyle tam eşitlik kontrolü ret verebilir. Kilit dosyasını bu fark yüzünden yeniden yazma. Kayıtların özeti değişiklik tespiti içindir, imzalı dış zaman damgası yoktur.

```powershell
python -m pip check
python -m tools.evaluate45 replay evidence45
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json
python -m tools.gate419
python -m tools.reliability42 compare ../baseline4419
```

Tam test için V34_TEST_DSN ve DATABASE_URL yalnız atılabilir PostgreSQL 16 sunucusunu göstermeli. HypoPG kurulu, pg_stat_statements önceden yüklenmiş ve Chromium veya Chrome kullanılabilir olmalı. Karşılaştırma için LAB_A ve LAB_B iki farklı geçici küme, baseline4419 ise v4.4.19 arşivinden çıkarılmış ayrı dizin olmalı. LAB_A ile deney geçici veri tabanı ve rol oluşturur. Daha önce kaydedilen veriyi yeniden puanlayan `replay` bir sunucuya bağlanmaz.

Yeni ölçüm almak için daha önce kullanılmamış bir dizinde aşağıdaki komutlar çalışır. Aynı üreticiyle yeni ölçüm almak bağımsız şablon sınaması sağlamaz.

```powershell
New-Item -ItemType Directory ../fresh45
python -m tools.workload45 development | Set-Content -Encoding ascii ../fresh45/development.json
python -m tools.evaluate45 freeze ../fresh45
python -m tools.evaluate45 collect ../fresh45
python -m tools.evaluate45 replay ../fresh45
```

**Ek analiz hesabı.** [breakdown.json](evidence45/breakdown.json) birincil kararı değiştirmeyen kırılımları içerir. Aşağıdaki kod proje kökünden mevcut kayıtları okuyarak bu dosyayı denetler.

```python
from pathlib import Path
import json,statistics
from tools.evaluate45 import read,ml
from policy45 import utility
root=Path('evidence45')
report=read(root,'report')
dev=read(root,'development')
test=read(root,'test')['test']
shadow=report['shadow']
models,info=ml.fit(*dev.values())
results=ml.predict(models,test)
assert len(set(r['id'] for r in [*dev['train'],*dev['selection'],*test]))==800
for i,(r,s) in enumerate(zip(results,shadow,strict=True)):
 assert s['id']==r['id'] and s['proposal']=='no_op'
 r['routed']=r["lag_ms"] if s["source"]=='observed' else s['estimate_ms']
 assert r['routed']>0
 assert len(r["outcomes"])==(8 if r["kind"]=="triple" else 2)
 for arm in r['outcomes']:
  assert -1<=utility(r,arm)<=1
groups=ml.blocks(results)
methods=report["policy"]["methods"]
def analysis(idx):
 rows=[results[i] for i in idx]
 stats={k:ml.metrics(rows,k) for k in ("previous","forest","lag_ms","routed")}
 rewards={k:statistics.fmean(m["values"][i] for i in idx) for k,m in methods.items()}
 return dict(n=len(idx),scores=stats,rewards=rewards)
out={"all":analysis(range(300))}
for key in ("schema","window","kind","op"):
 out[key]={k:analysis([i for i,r in enumerate(results) if r[key]==k]) for k in sorted({r[key] for r in results})}
shares={k:{cell:ml.share([results[i] for i in idx],k) for cell,idx in groups.items()} for k in ("previous","forest","lag_ms","routed","cost_ms")}
out["top5"]={k:statistics.fmean(v.values()) for k,v in shares.items()}
out["forest_difference_pp"]={k:ml.paired({c:shares["forest"][c]-v[c] for c in groups}) for k,v in shares.items()}
out["weighted_time_by_op"]={k:sum(r["calls"]*r["actual_ms"] for r in results if r['op']==k) for k in range(5)}
out['outcomes']=sum(len(r["outcomes"]) for r in results)
print(out['top5'],out['forest_difference_pp'],out['weighted_time_by_op'],out['all'],out['outcomes'])
print("non regex",analysis([i for i,r in enumerate(results) if r["op"]!=4]))
out['non_regex']=analysis([i for i,r in enumerate(results) if r["op"]!=4])
assert json.loads(json.dumps(out))==read(root,'breakdown')
```

**Geri dönüş.** Çevrimdışı araçları çalıştırmayı durdurmak yeterli. Eski sürüme gerekirse v4.4.19 kodunu kullan. Uygulama veritabanı şeması veya kalıcı indeks göçü yok.

**Kod okuması.** [collect ve trial](tools/workload45.py) → [freeze ve score](tools/evaluate45.py) → [paired](learning45.py) → [utility ve replay](policy45.py). Öğrenme geri bildirimi yalnız eğitimde seçilen eylemden gelir. Testteki alternatif ölçümleri sadece sonradan yapılan kıyaslama görür.

**Kendini kontrol et.** `0fb72e55` kaydında üç indeksin ortak analiz hariç başabaş çağrı sayısı kaçtır? Sabit gider 42,899 + 0,250 ms. Çağrı başına kazanç 0,374 − 0,097 / 32 ms. Yukarı yuvarlayınca 117 çağrı. Bu eşiği geçmek tek başına b indeksinin önüne geçtiğini göstermez.

## v4.4.19 ile izleyici karşılaştırması

[Ham 2.400 gözlem](evidence45/comparison.json) · [Yöntem](tools/reliability42.py). İki bağımsız kümede sürüm başına ve hedef başına 600 ölçüm. Her turda eski ve yeni sırası değiştirilerek aynı iki hedef sorgulandı. 12 ısınma turu puanlanmadı. Hata sayısı sıfır. Ölçüm dizilerinden P95, aralık ve karar ikinci kez hesaplanıp doğrulandı.

| Hedef | P50 eski → yeni (ms) | P95 eski → yeni (ms) | P95 değişimi | Farkın %95 aralığı (ms) |
|---|---|---|---:|---|
| A | 13,138 → 13,119 | 22,970 → 23,016 | +%0,20 | [−1,129, +1,739] |
| B | 13,047 → 13,181 | 22,940 → 23,076 | +%0,59 | [−1,207, +2,315] |

Ön kayıt nokta tahmininde en çok %5 artış öngörüyor. İki hedef de geçti. Aralıklar sıfırı ve %5'ten büyük artışları da içeriyor. Gelecek her koşulda %5 sınırının sağlandığı veya hızlanma gerçekleştiği sonucunu çıkarmıyoruz. Bu ölçüm izleyiciyi kapsar, yeni çevrimdışı eğitim ya da öneri süresini kapsamaz.

## Tam test karşılaştırması

[Kalite denetimi](evidence45/checks.json) · [Bağımlılık grafiği](evidence45/architecture.json) · [Yeni testler](tests/test_learning45.py)

| Ölçüt | v4.4.19 | v4.5.9 | Kabul |
|---|---:|---:|---|
| Test sayısı | 469 | 494 | 469 eski kimlik korundu, 25 eklendi |
| Başarısız / hata / atlanan | 0 / 0 / 0 | 0 / 0 / 0 | Geçti |
| Satır | %95,64 | %95,81 (6065/6330) | ≥%93 |
| Dal | %93,73 | %93,79 (2039/2174) | ≥%90 |
| Uygulama modülü / bağlantı / döngü | 65 / 211 / 0 | 67 / 213 / 0 | Döngü yok |
| JUnit süresi | 336,877 sn | 334,493 sn | Ayrı çalıştırmalar, hız testi sayılmaz |

Temiz kopyada bağımlılık, PostgreSQL 16, HypoPG, pg_stat_statements ve Chrome ile tam çalışma tamamlandı. Dalı olan 62 uygulama modülü arasındaki 15 kritik modülde en az %95, diğerlerinde en az %90 koşulu sağlandı. [learning45](learning45.py) 20/20, [policy45](policy45.py) 36/36 dal. Araçlar proje toplamına dahil. Ayrı uygulama modülü eşiğine tabi olmayan [evaluate45](tools/evaluate45.py) 49/50 ve [workload45](tools/workload45.py) 38/44 dal. Test kapsamı eksiksiz değil. Starlette TestClient ile httpx kullanımına ilişkin bir kullanımdan kaldırma uyarısı kaldı. Bu sürümde bağımlılık değişikliği yapılmadı.
