# v4.4.19 · Stabilizasyon raporu

[Ölçüm sözleşmesi](STABILIZATION-v4.4.md) · [v4.4.9](RELEASE-v4.4.md) · [Ham kayıtlar](evidence419/) · [v4.5 planı](ROADMAP-v4.5.md)

Bu çalışmanın referansı `39bb90689a5d3d1dbf57d3029dcc14645a672a00`. Kabul sözleşmesi ve son iki tohum kod değişikliklerinden önce `65f690d` içinde sabitlendi. Çalışmalar sentetik verilerle ve yerel, geçici PostgreSQL 16 kümelerinde yapıldı. Uygulama yetkilerinde ve metadata şemasında değişiklik yok.

## 4.4.10–11 · Önceki sonuçların denetimi ve JOIN sıralaması

İlk 252 SQL için [önceki 12 fark](evidence44/accuracy.json) tek bir şablonun 12 ayrı fiziksel yansımasıydı. `ON r.y = k.link AND r.x = k.other` koşulunda iki tarafta da adayları koşul sırasına göre oluşturmak r tarafında (y,x), k tarafında (link,other) üretiyordu. Etiket r tarafında (x,y) bekliyordu. İlk denemede kaynağın sütun sırasını kullandık. Kolon listesi ile yeniden adlandırılmış iki örnekte bu sıra da tutarlı olmadı.

[query_scope.analyze](query_scope.py) artık bir JOIN içinde iki ayrı kaynağı bağlayan eşitliklerde, her kaynağın **görünür** adlarını kendi içinde alfabetik sıralıyor. Sonra ilgili fiziksel sütunları kaydediyor. Yerel eşitlik filtreleri önceliğini koruyor. Bu kural, koşulların yazıldığı sıranın etkisini kaldırıyor. Alfabetik sıra her iş yükünde en ucuz indeks sırasını garanti etmez. İsim değişince aday sırası da değişebilir. Maliyet ve boyut doğrulaması ayrıca gerekir.

| Küme | v4.4.9 doğru / fazla / eksik | v4.4.19 | Kesinlik ve duyarlılık | Ağırlıklı kapsam |
|---|---|---|---|---|
| [252 SQL](evidence419/development.json) | 504 / 12 / 12 | 516 / 0 / 0 | %97,67 → %100 | %71,68 |
| [220 SQL](evidence419/holdout.json) | 460 / 0 / 0 | 460 / 0 / 0 | %100 → %100 | %72,73 |

Her iki sette yanlış hedef sıfır. [Manifesto](tools/manifest44.py), [ikinci küme](tools/holdout44.py), kilit özetleri ve önceki sonuç dosyaları korundu. İki küme de artık regresyon verisidir. İkinci kümenin önceki adı holdout olsa da bu sürümde görüldü. Bu sonuçlardan gerçek müşteri sorgularındaki kesinliği çıkaramayız. Eski SQL testinin beklentisi 12 tarihsel hatanın varlığını ve yeni sürümde tamamının düzeldiğini ayrı ayrı denetler.

## 4.4.12 · İnceleme adayları

[live_advisor.advise](live_advisor.py) çözemediği bazı basit tek tablo sorgularını [inspect_predicate](review_keys.py) ile ayrıca inceler. Yeni `review_candidates` alanı yalnız inceleme bulgusu olduğunda döner. Her bulguda `review_only=true` vardır. Tek bir `WHERE` ifadesinde 2–8 farklı sütun üzerinde eşitliklerle bağlanan OR için ayrı tek sütunlu indeksler, text için LOWER ve UPPER eşitliği değerlendirilir. Çözümsüz kaynak, ek koşullar, belirsizlik, destek dışı tür veya fonksiyon varsa kapsamı genişletmeyiz.

Örneğin `customer=51 OR ref=73` için `fields=["customer","ref"]` iki ayrı anahtarı belirtir. [PostgreSQL deneyinde](evidence419/review.json) 100.000 satırlık geçici tabloda iki Bitmap Index Scan bir BitmapOr düğümünde birleşti. LOWER ve UPPER ayrı ifade indekslerini kullandı. [Deney kodu](tools/review419.py) yalnız kendi sabit sorgularını EXPLAIN ile planlar. Bu gözlem indekslerin sorgu gecikmesini ne kadar değiştirdiğini ispatlamaz. Canlı SQL yürütülmedi. Bu alan ne otomatik aday, ne de onaylı kalıcı uygulama girdisidir. Mevcut indeks olup olmadığını, fonksiyonun hedefteki gerçek bağlamını ve faydayı operatör doğrulamalıdır. İnceleme kayıtları kapsam payına eklenmedi.

## 4.4.13–14 · Koşulsuz projeksiyonlar ve bağlam ayrımı

[analysis_cache](analysis_cache.py) iki ayrı maliyeti azaltır.

1. Şema nitelikli, çıplak ASCII sütun listesi içeren yalın SELECT için tüm metni doğrulayan dar bir kural var. İsteğe bağlı sayısal veya PostgreSQL parametreli LIMIT kabul edilir. Bütün adların katalogda karşılığı aranır. Bu biçimde filtre veya sıralama yoktur. İndeks adayı üretilmez. Diğer biçimler SQLGlot'a gider. Kısa yol normalleştirilmiş parmak izini korumalıdır.
2. Analiz sonucu en son kullanılan 1.024 giriş tutulacak şekilde süreç içinde sınırlandırılır. Anahtar, SQL özetinin yanı sıra arama yolu ve görünür fiziksel tablo, sıralı sütun ve tip bilgilerini içerir. Ham SQL, AST, bağlantı, sayaç ve süreler saklanmaz. Fiziksel adlar ve özetler süreç belleğinde tutulur. İndeks varlığı her çağrıda yeniden kontrol edilir. Kilit yalnız önbellek işlemlerini korur. Eşzamanlı iki ilk istek aynı analizi ayrı hesaplayabilir. 4.096 karakteri aşan veya çok sayıda aday üreten ifadeler saklanmaz.

[İlk stres koşusu](evidence419/stress_first.json) başarısız oldu. Sayısal LIMIT testinde çalışan yol, pg_stat_statements tarafından döndürülen `LIMIT $1` biçimini kaçırdı. Geniş ifadelerin süre kazancı %0,96 ve API durumu partial idi. Parametreli LIMIT desteği ve birebir parmak izi testleri eklendi.

[Deney düzeni](tools/stress419.py) her kolda 501 tablo, 1.006 uygun ifade, 1.000 seçili sorgu ve dört ayrı soğuk süreç kullanır. Çalıştırma sırası dönüşümlüdür. Eski sürümde API süre aşımına girdiğinden kazanç hesabı için her iki sürümün süre sınırsız, tam `advise` işlemleri ayrı ölçülür. Toplam API süresi FastAPI TestClient çağrısıdır, ağ katmanı hariçtir. Aynı senaryodaki tüm tam analizlerin JSON özeti eşleşmelidir. İlk filtrelenmiş örneklem yalnızca yalın projeksiyon yüküdür. CTE, JOIN ve genel ifadeler için aynı hızlanma beklenmemelidir.


| [Soğuk deney](evidence419/stress.json) | v4.4.9 tam analiz | v4.4.19 tam analiz | v4.4.9 API | v4.4.19 API |
|---|---:|---:|---:|---:|
| Kısa ifadeler | 806,51 ms | 19,14 ms | 873,11 ms | 93,91 ms |
| Geniş ifadeler | 25.396,67 ms | 163,73 ms | 8.027,17 ms, 4/4 kısmi | 289,51 ms, 4/4 örneklem tamam |

Geniş analizde medyan azalma %99,36. Dört kısa ve dört geniş istekte 1.000'er ifade alındı, 6'şar ifade limit dışında kaldı. Süreler salt karşılaştırma deneyidir. Bazı turlarda aynı makinede ayrı test işleri de vardı. Bunun için normal izleyici gecikmesini ayrıca iki kümede ölçtük. 8 saniyelik yazılım bütçesi ve kısmi durumda öneri vermeme davranışı korundu.


[Önbellek deneyinde](evidence419/memory.json) ayrı süreçlerde 3.072 farklı SQL anahtarına ait yanıtlar denetlendi. Her 1.024 çağrıda GC sonrasında Python'un tuttuğu bellek kaydedildi. Son noktada eski sürüm 26.971, yeni sürüm 1.067.493 bayt tuttu. 1.024, 2.048 ve 3.072 çağrıdan sonra giriş sayısı hep 1.024 kaldı. Üst sınır giriş adedidir. İsim uzunlukları ve aday sayısına göre gerçek bellek değişir. Worker sayısıyla toplam maliyet artar. Bu kısa deney süreç belleğinin tamamını veya saatler süren yükü kapsamaz.

<details>
<summary>Bellek deneyini yeniden çalıştırma</summary>

Aşağıdaki betiği ayrı bir dosyaya kaydet. İlk komut satırı argümanı olarak önce v4.4.9, sonra v4.4.19 dizinini ver.

```python
from pathlib import Path
import gc
import importlib
import json
import sys
import tracemalloc
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import live_advisor as a
tables={('s','t'):dict(columns=["x","y"],types=["integer","integer"],indexes=[])}
def run(i):
    q=f"select * from s.t where x={i} and y=2"
    result=a.advise(tables,[],[(i,q,2,8)])
    assert result["coverage"]["resolved"]==1
    assert len(result['suggestions'])==3
run(0)
if hasattr(a,'clear_analysis_cache'):
    a.clear_analysis_cache()
gc.collect()
tracemalloc.start()
out=[]
for i in range(1,3073):
    run(i)
    if i%1024==0:
        gc.collect()
        retained,peak=tracemalloc.get_traced_memory()
        entries=len(sys.modules["analysis_cache"]._cache) if "analysis_cache" in sys.modules else 0
        out.append(dict(n=i,retained=retained,peak=peak,entries=entries))
print(json.dumps(out))
```
</details>

## 4.4.15–16 · Arama kalitesi ve hesap maliyeti

[Portföy seçiminde](portfolio.py) tahmini ikili etkileşimi Δ(i,j) = F({i,j}) − F({i}) − F({j}) olarak hesaplıyoruz. Örneğin tekil kazançlar 100 ve 90, birlikte kazanç 110 ise etkileşim −80 birim. Büyük bir kümenin ön tahmini tekil kazançlar toplamı ve kümedeki tüm ikili etkileşimlerin toplamıdır. Tahmin yalnız hangi kümeye önce bakılacağını belirler. Sonuç için her zaman ölçülen ortak skor kullanılır.

Varsayılan tam arama sınırı 6 uygun adaydır. Yaklaşık aramada n(n+1)/2 + 3n bütçeye sığıyor ve n ≤12 ise uygulanabilir çiftler ölçülür, sonraki kümeler sıralanır. Uygun küme sayısı fazla ise kalan bütçenin dörtte biri yerel arama için saklanır. Daha büyük gruplarda 2ⁿ küme sıralaması devreye girmez. Dar bütçede v4.4.9'daki önce derinleşme davranışı sürer. 96 sayısı pahalı ortak plan değerlendirmelerini sınırlar. Sıralamanın kendi CPU maliyeti bu sayıya girmez. Tam arama ayrı bir doğrulama modudur.

[Yedi yöntem](tools/strategies419.py) aynı 8 ve 10 adaylı problemlerde çalıştırıldı. Her çözücü yalnız aday kimliği, boyut, disk sınırı ve ortak skora erişti. Optimum ayrı bit maskesi döngüsüyle hesaplandı. Yalnızca kapasiteye göre dalları eleyen derinlik öncelikli arama kullanıldı. Genel ortak skor için geçerli bir fayda üst sınırı bilinmediğinden klasik Branch and Bound ile güvenli ek budama iddiası yoktur. Aşağıdaki tablo önceden ayrılmış 441901 ve 441902 tohumları için 400 problemden optimumu pozitif 390'ını kapsar. Sıfır optimumlu 10 problemde göreli kayıp tanımsızdır.

| Yöntem | Optimum | Ortalama kayıp | En kötü kayıp | Ortalama ölçüm |
|---|---:|---:|---:|---:|
| Kapasiteye göre budama | 323 | %2,399 | %44,79 | 77,98 |
| Açgözlü | 206 | %9,080 | %62,14 | 26,77 |
| Açgözlü ve değişim | 279 | %4,364 | %52,49 | 33,85 |
| Yerel arama | 287 | %4,203 | %52,49 | 36,93 |
| Beam Search, genişlik 4 | 334 | %1,914 | %49,82 | 57,23 |
| v4.4.9 | 324 | %1,863 | %35,06 | 59,67 |
| v4.4.19 | 390 | %0 | %0 | 74,57 |

[Ham sonuçlarda](evidence419/strategies.json) her yöntemin her satırı optimum, ölçülen skor ve değerlendirme adedidir. Geliştirme tohumlarındaki 390 pozitif optimumun 321'i eski, 390'ı yeni sürümde bulundu. Dört grupta da yeni medyan kayıp %0. Aynı 96 üst sınırı altında yeni gruplarda ortalama çağrı sayısı yaklaşık %25 arttı. Bu, sorgu süresinde %25 iyileşme anlamına gelmez.

**Karşı örnek.** [Üçlü etkileşim testi](tests/test_stabilization.py) yalnız belirli üçlü bir araya gelince 100, diğer her durumda 0 puan veriyor. On aday ve üç birim kapasitede 96 çağrı bu üçlüyü kaçırıyor. 200 bütçeyle bulunuyor. Dolayısıyla yeni algoritma için en kötü kayıp %15 garantisi yok. Ölçüt yalnız önceden tanımlanmış deney dağılımında geçildi.

[Gerçek HypoPG kontrolünde](evidence419/search.json) yedi adayda 28 değerlendirmeyle referans skor 6.231,34 bulundu. [Son tekrarda](evidence419/search_final.json) PostgreSQL maliyet tahmini 6.224,71 çıktı. Her koşuda arama kendi referansıyla tam eşleşti. Bu sayılar plan maliyeti birimindedir. Ayrı boyut deneyinde 278.528 baytlık tahmine karşı gerçek boyut 1.359.872 bayt oldu. 500.000 bayt sınırıyla sonuç `physical_budget`, kalan indeks sıfır. Deney geri alma kullandı.


### Ek dağılım kontrolü

İkili faydalar üzerinden sıralama, ikili bonuslarla hazırlanmış problemlerde avantajlıdır. Bu yüzden kabul gruplarını açtıktan sonra ayrıca 100 yeni problem ürettik. Burada her indekse bir temel fayda veriliyor. Dört farklı üçlüden biri tamamlanınca 35 puan daha geliyor. Tekli ve ikili puanlarda üçlü bonusu görünmüyor. İlk sonuç üçlü araştırmasını tasarlamak için kullanıldı.

| [Üçlü bonus deneyi](evidence419/triples.json) | v4.4.9 | İlk ikili sıralama |
|---|---:|---:|
| Optimum | 58/100 | 83/100 |
| Medyan kayıp | %0 | %0 |
| Ortalama kayıp | %8,73 | %3,00 |
| En kötü kayıp | %58,23 | %40,87 |

İlk denemede üç hedef kaçtı. Bu nedenle 192204 tohumu artık geliştirme verisi. Son sürümde 10 veya daha az aday, ikili tarama yapabilecek kadar bütçe ve tüm alt kümeleri incelemek için yetersiz bütçe varsa her adayın iki yönde ikişer komşusuyla oluşturduğu çiftler önce sınanır. Bu örnek çiftlerin tümü kapasiteye sığıyor ve hepsinde skor tam olarak tekil skorların toplamına eşitse arama `triple_probe` yoluna gidebilir. Aksi halde normal ikili değerlendirme korunur. Ölçülmemiş ikili etkileşimlerin sıfır varsayılması ve aday dizilişi aramanın riskleridir.

[explore_triples](portfolio.py) aday kümenin tahminine daha önce ölçülmemiş üçlü başına en yüksek pozitif tahminin onda birini ekler. Gerçek skor ile tahmin arasındaki fark, sonraki değerlendirmelerde paylaşılan üçlüler için ipucu olarak kullanılır. Son kararı yalnız ölçülen değerler verir. Bu yöntem gerçek veritabanı planlarında ikili etkileşimlerin tam sıfır olmasını gerektirdiğinden dar bir alanda etkindir.

| [Son kontrol](evidence419/triple_check.json) | Optimum önce → sonra | Ortalama kayıp | En kötü kayıp |
|---|---:|---:|---:|
| 192204, geliştirme | 58 → 100 | %8,73 → %0 | %58,23 → %0 |
| 192205, yeni 100 problem | 44 → 99 | %14,49 → %0,046 | %54,87 → %4,63 |

Yeni grupta medyan kayıp %5,55'ten %0'a indi. Her iki grup kapasite ve 96 çağrı sınırını geçti. Son değişiklikten sonra ilk dört grubun tüm ölçümleri tekrarlandı ve birebir eşleşti. Ana grupların ve ek grubun veri dağılımları farklıdır. Bu nedenle toplam bir başarı oranına dönüştürülmediler. [Yeniden üretim](tools/triples419.py) aynı sentetik işlevi kullanır. Eski sürüm için `tools.search44.choose` yerine `../baseline449/portfolio.py` içindeki `choose` kullanıldı.

## 4.4.17–19 · Kabul kontrolleri

[İki PostgreSQL kümesinde karşılaştırma](evidence419/comparison.json) hedef başına 12 ısınma turu ve 600 AB/BA turundan oluşur. İki ayrı sunucuya eşzamanlı bağlanılır. Her sunucuda 2 CPU ve 768 MiB sınırı var. Aynı kaynaklar, sırayla eski ve yeni sürüme sunulur. Test tekrarlanan sorgular için normal havuzlu izlemeyi ölçer. Bu iş yükünün önbellek isabeti yüksektir. HTTP, farklı SQL metinleri ve sık değişen kataloglarda aynı kazanç varsayılamaz.

| Hedef | v4.4.9 P95 | v4.4.19 P95 | Değişim | Fark için %95 aralık | Hata |
|---|---:|---:|---:|---:|---:|
| Sales | 33,333 ms | 25,912 ms | −%22,26 | −9,44 … −5,49 ms | 0/1.200 |
| Logistics | 33,207 ms | 26,491 ms | −%20,22 | −9,87 … −4,98 ms | 0/1.200 |

Yeniden örnekleme AB/BA çiftlerini korur. İki hedefte de hem artış olmaması hedefi hem de +%5 üst sınırı geçildi. Eski rapordaki makine sürelerini kullanmak yerine v4.4.9 yeniden ölçüldü.

### Başarısız denemeler ve düzeltmeler

İlk odaklı testte altı adaylı örneğin 10 çağrıda tüm yöntemlerle üçlüye ulaşmasını beklemiştik. Açgözlü ve demet araması iki seviyeye ulaşabildi. Test 10 ve 96 bütçeyi ayrı doğruluyor. Geçmişten öğrenme testinde içe aktarılan örnek sayısı rapor sözlüğünün count alanıyla ölçülüyor. İlk tam testte eski %10 performans kuralı için yazılmış bir beklenti başarısız oldu. Karşılaştırmanın yeni varsayılan sınırı %5. Eski sınırı açıkça vererek önceki davranışı ayrı testte koruduk. Ayrıca modül denetimi tahmin ve geçmişten öğrenme kapalıyken üç modülde eksik dal yakaladı. İki modu da kapsayan testler eklendi.

[tools.gate419](tools/gate419.py) her uygulama modülünün dal oranını, toplam satır ve dal oranlarını, eksik modülleri ve döngüleri denetler. `tools` deney araçları toplam kapsamda yer alır. Modül eşikleri statik uygulama grafiğine göre zorunludur. Dalı olmayan dosyalar için yüzde hesaplanmaz. Değerlendirme dosyalarında komut satırı davranışı ile gerçek PostgreSQL deneyleri ayrı test edildi. Birim testlerinde dış model servisi çağrılmadı.

### Yerel son koşu

[Sonuç dosyası](evidence419/checks.json) ve [statik bağımlılık grafiği](evidence419/architecture.json). Temiz kopyada PostgreSQL, HypoPG, pg_stat_statements ve Chrome ile 469 test 336,87 saniyede geçti. v4.4.9'daki 428 test kimliği korundu. 41 yeni test eklendi. Atlanan, başarısız ve hata veren test sayısı sıfır. Tek uyarı Starlette TestClient için httpx kullanımının ileride kaldırılmasıyla ilgili.

| Kontrol | v4.4.9 | v4.4.19 |
|---|---:|---:|
| Satır | 5.211/5.439 · %95,81 | 5.599/5.854 · %95,64 |
| Dal | 1.701/1.848 · %92,05 | 1.897/2.024 · %93,73 |
| external_validation dal | 7/10 | 10/10 |
| Modül / bağımlılık / döngü | 63 / 208 / 0 | 65 / 211 / 0 |

Satır kapsamı yaklaşık 0,16 yüzde puan azaldı. Yeni 415 satırın net 388'i kapsamda. Ayrı süreçlerde çalıştırılan deney araçlarının kodu da toplam paydaya girer. Örneğin stres deneyindeki 51 satır pytest izlemesinin dışında kaldı. 13 kritik modülün 13'ü %95 dal eşiğini geçti veya yakaladı. Dal içeren diğer 47 uygulama modülünün tamamı en az %90 düzeyinde. 5 modülde dal yoktur. En düşük kritik değer `index_lab.py` için 38/40. [Eski test](tests/test_release44.py) önceki sonuçların optimumunu ve yeni sonuçların fiili skorunu karşılaştırıyor. Algoritma değiştiği için eski yaklaşık skorların birebir tekrarı aranmıyor.

## Yeniden çalıştırma

Python 3.11, proje bağımlılıkları, Playwright tarayıcısı ve coverage 7.18.0 kullan. `LAB_A` ve `LAB_B` için ayrı, geçici PostgreSQL 16 kümeleri gerekir. HypoPG kurulu, pg_stat_statements önceden yüklenmiş olmalı. Test sunucusunda pg_stat_statements.max=20000 kullanıldı. `V34_TEST_DSN` ile `DATABASE_URL` geçici test sunucusuna ait olmalı. Betikler veritabanı ve rol oluşturabilecek laboratuvar hesabı gerektirir. Üretimde çalıştırma.

```sh
git worktree add --detach ../baseline449 39bb90689a5d3d1dbf57d3029dcc14645a672a00
python -m pip check
python -m tools.accuracy44 ../baseline449
python -m tools.accuracy44 .
python -m tools.accuracy44 ../baseline449 --final
python -m tools.accuracy44 . --final
python -m tools.review419
python -m tools.search44
python -m tools.strategies419 ../baseline449
python -m tools.triples419
python -m tools.stress419 ../baseline449
python -m tools.reliability42 compare ../baseline449
python -m coverage run -m pytest -q -rs --junitxml=results.xml
python -m coverage json
python -m tools.gate419
```

[GitHub Actions](https://github.com/BaturalpB/autonomous-db-tuner/actions?query=branch%3Arelease%2Fv4.4.19) üzerinde Python CI ile ayrı başlatılan Paired monitor regression aynı commit'te doğrulanır. Uzak performans karşılaştırmasının ham çıktısı `paired-monitor` arşivinde bulunur. Geniş sorgu stres serisi ve yedi yöntemin karşılaştırması yerelde ölçülür.

## Geri dönüş ve v4.5

Sorun çıkarsa izleyiciyi yeniden başlatmak süreç içi önbelleği boşaltır. Önceki davranış için v4.4.9 koduna dön. Yeni bir metadata göçü veya kalıcı indeks yoktur. İki sürümün oluşturduğu adayları karşılaştırırken birleşik anahtar sırasını dikkate al. [v4.5 veri sözleşmesi](ROADMAP-v4.5.md) için bu deneylerde görülen şablonları son testten ayır. Yeni bir politika karşılaştırmasında aynı arama bütçesinin yanında gerçekten kullanılan plan sayısını da raporla.

**Kod okuması.** [lookup](analysis_cache.py) → [advise](live_advisor.py) → [pair_ranking ve trial](portfolio.py). Bir tabloya yeni indeks eklenince aynı SQL ve sütunlar için önbellekten alınan bir sonuç neden eski bir öneri göstermiyor?

**Kontrol.** Önbellekten fiziksel anahtarlar alınır. Her gözlemde `candidate` güncel indeks ön eklerini kontrol eder. Sütun sırası veya arama yolu değiştiğinde bağlam özeti de değişir. `tests/test_stabilization.py` bu ayrımı ayrı örneklerle doğrular.
