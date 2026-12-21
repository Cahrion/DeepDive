# DeepDive (masaüstü ajanı)

DeepDive ekranı görür ve senin yerine fareyi/klavyeyi kullanır. Beyin: bilgisayardaki **Claude Code** (`claude -p`).
Bağlantıyı ilk açılışta sen seçersin: kendi **Anthropic API anahtarın** ya da kendi **Claude Code girişin**.

> **Uyarı:** DeepDive bağımsız, resmî olmayan bir projedir. Anthropic ile bir bağlantısı yoktur; Anthropic tarafından
> onaylanmamış ya da desteklenmemiştir. “Claude” ve “Claude Code” Anthropic PBC'nin ticari markalarıdır; burada yalnızca
> DeepDive'ın birlikte çalıştığı yazılımı belirtmek için geçer.
>
> DeepDive bilgisayarını senin adına kontrol eder: tıklar, yazar, uygulama açar. Yapay zekâ hata yapabilir. Önemli
> verilerin olduğu bilgisayarda dikkatli kullan, çalışırken başında ol. Kullanımdan doğan sonuçlar senin
> sorumluluğundadır; yazılım “olduğu gibi”, hiçbir garanti olmadan verilir (bkz. [LICENSE](LICENSE)).
>
> Anthropic hizmetlerini kullanırken [Anthropic koşullarına](https://www.anthropic.com/legal) uymak sana düşer.
> Claude aboneliğinin (Free/Pro/Max) üçüncü taraf araçlarla kullanımı bu koşullarla sınırlanabilir; emin değilsen
> API anahtarı seçeneğini kullan.

## Kurulum
1. Windows 10/11, Python 3.12.
2. Claude Code: PowerShell'de `irm https://claude.ai/install.ps1 | iex`
3. Proje klasöründe:
   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
4. `baslat.bat` ile aç. **İlk açılışta kurulum penceresi çıkar:**
   - **Bağlantı**: Anthropic API anahtarı (console.anthropic.com → API Keys; Windows şifrelemesiyle yalnız bu
     bilgisayarda saklanır, ücret senin hesabına yazılır) ya da kendi Claude Code girişin.
   - **Sesli komut**: mikrofon dinlensin mi? İstersen **sesini tanıt**: 3 kısa cümle okursun; mikrofon seviyen ve
     “DeepDive” sözünü senin sesinden nasıl duyduğu kaydedilir, böylece seni daha iyi anlar. Ses kayıtları saklanmaz.
5. Ayarlar `ayarlar.json`'da durur (git'e girmez). Kurulumu yeniden açmak için `baslat.bat --kurulum` ya da `ayarlar.json`'ı sil.

Ses modelleri (Whisper, Vosk) ilk kullanımda `modeller/` klasörüne indirilir (~1,6 GB).

## Başlatma
- `baslat.bat` → pencere açılır. Görevi yaz, Enter.
- `baslat-kuru.bat` → DeepDive karar verir ama fare/klavye **hareket etmez**, sadece yazılır (deneme için).
- Komut satırı: `.venv\Scripts\python.exe claude_kopru.py --kuru "Not Defteri'ni aç"`

## Sesle kullanım
- **“DeepDive, …” de**: mikrofon sürekli dinler; cümle “DeepDive” ile başlıyorsa görev olarak alınır, sustuğunda kendisi gönderir. Çalışırken “DeepDive, dur” der durdurursun.
- **Ctrl+Shift+Space**: bir kez bas ve konuş; “DeepDive” demene gerek yok, susunca gider.
- **🎙** (yeşil = otomatik dinleme açık): tıklayınca otomatik dinlemeyi aç/kapat.
- **Konuşurken canlı yazı**: tepedeki hapta söylediklerin ~0,25 sn'de bir yazılır (Vosk, küçük Türkçe model). Bu ara yazıdır; asıl metin konuşma bitince Whisper'dan gelir.
- **Asıl yazıya çevirme ekran kartında** (Whisper `large-v3-turbo`, ONNX + DirectML): bir cümle ≈ 0,56 sn. 0,3 sn susunca çeviri **erken** başlar; konuşmaya devam edersen atılır.
  Hızın sırrı **kısa pencere**: Whisper normalde her seferinde 30 sn'lik pencereyi işler (kodlayıcı 1,7 sn); `kisa_kodlayici.py`
  kodlayıcının 10 sn'lik sabit boyutlu kopyasını üretir (`encoder_model_fp16_1000.onnx`, ilk açılışta kendiliğinden, 0,33 sn).
  18 kayıtta kelime hata oranı %29,1 → %30,8, süre 1,96 → 0,56 sn. 9,5 sn'den uzun konuşmada tam kodlayıcı o an yüklenir.
  Eski davranış için: `set SKYDIVE_KISA_KARE=0`.
  Ekran kartı modeli yoksa işlemciye döner (≈ 10–12 sn). Zorlamak için: `set SKYDIVE_STT=cpu` / `dml`.
- **Çalışırken de dinler**: “dur”, “durdur”, “yeter”, “iptal” dersen ara yazıdan anında yakalanır ve durur (“DeepDive” demene gerek yok).
- **Sesli sohbet**: bir kez “DeepDive, …” deyince sohbet açık kalır; sonraki komutları “DeepDive” demeden söylersin.
  “Çıkış” (ya da “yazıya geç”, “bu kadar”) deyince, 🎙'a tıklayınca veya kutuya yazıp Enter'a basınca yazılı moda dönülür.
- **Belirsiz komutta sorar**: DeepDive emin değilse tepede soru çıkar; sesle (“DeepDive” demeden) ya da pencereye yazıp Enter ile cevaplarsın.
- Konuşma bitti saymak için sessizlik: 0,6 sn (`set SKYDIVE_SESSIZLIK=0.8` ile uzatılır).
- **Konuşurken önden gönderim (varsayılan kapalı)**: ilk kısa duraklamada taslak metin + ekran modele gider, eylemler
  `kapi.flag` silinene (kesin metin gelene) kadar bekletilir. Ölçümde kazanç çıkmadı: Vosk taslağı komutları yanlış duyuyor
  (“Claude, Not Defteri'ni aç” → “pilot motifleri ağaç”), küçük Whisper işlemcide 3 sn sürüyor; kısa pencereli büyük Whisper
  kesin metni zaten ~0,9 sn'de veriyor. Denemek için: `set SKYDIVE_ONDEN=1` (taslak küçük Whisper'dan gelir).
- **Sesli onay**: sesli görevde riskli adım geri sayımla değil, açık “evet” ile yapılır (30 sn cevap yoksa iptal).
- **Gizlilik**: ses bu bilgisayarda yazıya çevrilir, hiçbir yere gönderilmez. Modele yalnız yazıya dönmüş komut ve ekran görüntüsü gider.

## Görünüm
- Ekranın tepesinde, ortada küçük komut kutusu. 🎙'a tıkla (ya da Ctrl+Shift+Space): kutu kaybolur, tepede DeepDive logosu ve söylediklerin çıkar. ≡ günlüğü açar.
- Logo ve imleç: içinde kıvılcım olan ok imleç (`logo.py`, `deepdive.ico`). Animasyon yok; katman boştayken çizim yapmaz.
- Tepede hap: dinlerken canlı ses dalgası, düşünürken noktalar, iş yaparken ne yaptığı.
- Ekranda **DeepDive imleci**: tıklayacağı yere süzülür, tıklayınca dalga çıkar, yazarken yazdığı metin balonda harf harf görünür.
- Gerçek fare tıklama anında hedefe gidip hemen eski yerine döner. Katman ve pencere ekran görüntüsüne girmez.

## Müdahale = durdur
Görev çalışırken **fareyi oynatır, tıklar ya da bir tuşa basarsan** DeepDive hemen durur ve kontrol sana geçer.
Kendi tıklamaları/tuşları sayılmaz (Windows "enjekte" bayrağıyla ayrılır). Durunca basılı bıraktığı
tuş ve düğmeler (Ctrl, Shift, sol tık…) bırakılır, takılı kalmaz.

## Hız
- **Pikselsiz araçlar**: `uygulama_ac` (Başlat menüsündeki ada göre, Türkçe adlarla), `url_ac` (adres ya da Google araması),
  `ogeleri_listele` / `ogeye_tikla` (Windows UI Automation: düğme/menü/sekmeye adıyla tıklama). Not Defteri'ni açmak 7 tur yerine 2–3 tur.
- **Bağlam**: görev bitince oturum 90 sn açık kalır; o arada gelen “şimdi onu kaydet” gibi komut öncekini bilir
  (`SKYDIVE_BAGLAM_SN`). Hazırda 2 Claude Code süreci bekler (`SKYDIVE_HAVUZ`).
- **Makro**: yalnız koordinatsız adımlarla (uygulama_ac, url_ac, ogeye_tikla, yaz, tus) biten görev `makrolar.json`'a kaydedilir;
  aynı komut tekrar gelince yapay zekâ beklenmeden ~1–2 sn'de yerelde oynatılır. Bir öğe bulunamazsa makro silinir, görev modele geçer.
  Kapatmak için `set SKYDIVE_MAKRO=0`; unutturmak için `makrolar.json`'dan satırı sil.
- Model arka planda hazır bekler; görevle birlikte **o anki ekran görüntüsü** gider (konuşma biter bitmez, çeviriyle aynı anda alınır), ayrıca istemek için tur harcanmaz.
- **Refleks aracı** (`degisince_tikla`): model "şu bölgede bir şey belirince tıkla" diye önceden planlar; ekranı yerel döngü ~20 ms'de bir izler ve değişince model beklenmeden tıklar.
- Her görevden sonra günlükte `⏱ sessizlik · STT · ilk yanıt · ilk eylem · söz sonu→eylem` satırı çıkar; hepsi `kayitlar/olcum-canli.jsonl`'e de yazılır.
- Ölçüm araçları: `olcum.py` (ekran, refleks, model, ekran_eylem, stt, sonlanma, uctan). Kendi sesinle doğruluk testi: `kayit_al.py`, sonra `olcum.py stt kayitlar/test-ses dml cpu`.

## Kısayollar
| Tuş | İş |
|---|---|
| Ctrl+Space | Pencereyi aç/kapa |
| Esc Esc (hızlı) | Çalışan görevi durdur |
| Fareyi oynat / tıkla / tuşa bas | Çalışan görevi durdur (müdahale) |
| Esc (geri sayımda) | Riskli adımı iptal et |
| Fareyi sol üst köşeye at | Acil durdurma |

## Güvenlik
- Gönderme, silme, ödeme, form gönderme, ayar değiştirme öncesi 5 sn geri sayım çıkar; iptal edilmezse yapılır (sesli görevde açık “evet” gerekir).
- **Yerel koruma**: model onay istemeyi unutsa bile, tıklanacak öğenin adı “Gönder / Sil / Öde / Satın al / Yayınla…” ise
  (UI Automation ile okunur) son 30 sn'de onay alınmadıysa tıklama yapılmaz.
- Metin panodan değil, Unicode tuş olaylarıyla yazılır: Win+V geçmişine bir şey düşmez.
- Parola/kart/kimlik yazmaz, alım-satım ve para transferi yapmaz (sistem talimatında).
- Her adım `kayitlar/` içinde `.jsonl` olarak saklanır (ekran görüntüsü kaydedilmez).
- Varsayılan olarak ana ekranı (0,0 noktasını içeren monitör) görür; `ekran_sec` ile başka monitöre geçebilir.
- Ağ: DeepDive dışarıdan bağlantı kabul etmez; parçaları yalnız `127.0.0.1` üzerinden konuşur. Dışarı giden tek trafik Claude Code'un Anthropic'e istekleridir.
- Global klavye kancası ve sürekli mikrofon kullandığı için bazı antivirüsler uyarı verebilir.

## Dosyalar
- `arayuz.py` – pencere, Ctrl+Space, çift Esc
- `kurulum.py` – ilk açılış: bağlantı seçimi ve ses tanıtma
- `ayarlar.py` – `ayarlar.json` okuma/yazma, API anahtarını şifreleme (Windows DPAPI)
- `claude_kopru.py` – görevi `claude -p` ile çalıştırır, adımları günlüğe yazar
- `masaustu_mcp.py` – modele ekran/fare/klavye araçlarını veren MCP sunucusu
- `geri_sayim.py` – riskli adım geri sayımı
- `ses.py` – sürekli dinleme, sessizlik algılama, ara transkript (Vosk), Whisper (işlemci)
- `whisper_onnx.py` – Whisper'ı ekran kartında (DirectML) çalıştırır
- `kisa_kodlayici.py` – Whisper kodlayıcısının kısa pencereli kopyasını üretir
- `mudahale.py` – kullanıcı müdahalesini algılar, takılı tuşları bırakır
- `refleks.py` – ekran değişince yerelde anında tıklama
- `uia.py` – uygulama/adres açma, pencere öğelerini adıyla bulma, riskli düğme denetimi
- `makro.py` – başarılı görevleri kaydedip yapay zekâsız oynatma
- `olcum.py`, `kayit_al.py` – gecikme ve doğruluk ölçümleri
- `katman.py` – tepe hapı ve DeepDive imleci
- `ajan.py` – ekran görüntüsü + fare/klavye uygulayıcı (ayrıca API ile tek başına da çalışır)

## Lisans
[MIT](LICENSE). Bağımlılıklar ve indirilen modeller kendi lisanslarıyla gelir (Whisper: MIT, Vosk: Apache-2.0).
