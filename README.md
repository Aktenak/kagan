<div align="center">

<img src="gorsel/logo.svg" width="112" alt="Kağan logosu">

# Aktenak Kağan

**Bilgisayarında çalışan Türkçe yapay zekâ asistanı (Windows)**

Hesap yok; yerel modelle sohbetler ve notlar bilgisayarında kalır.

**[Son sürümü indir](https://github.com/Aktenak/kagan/releases/latest)** · [Tanıtım sayfası](https://aktenak.tech/projeler/kagan/) · [Sürüm notları](https://github.com/Aktenak/kagan/releases/tag/v0.3.4) · [English](#english)

<img src="gorsel/ekran.png" width="820" alt="Kağan penceresi: solda sohbet listesi, ortada notlarda arama yapan bir sohbet ve yanıtın altında kaynak not.">

</div>

> 0.3.4 bir deneme sürümüdür. Şimdilik yalnız NVIDIA ekran kartlı tek bir bilgisayarda denendi. Sorun yaşarsan [Issues](https://github.com/Aktenak/kagan/issues) bölümüne yaz.

## Neler yapar

- Yanıt yazıldıkça görünür; istediğin an durdurur, mesajını düzenler ya da yanıtı yeniden üretirsin.
- Sohbetlerin saklanır, içlerinde arama yaparsın ve kaldığın yerden sürdürürsün.
- Modelin bilgisayarına uygun olup olmadığını ve ölçülen hızını gösterir. Boşta kalan model bellekten çıkar, yazmaya başlayınca geri gelir.
- Terminalde bir proje klasöründe `kagan` yazınca o klasördeki dosyaları listeler, arar, okur ve sorunu yanıtlar. Dosya değiştirmez, komut çalıştırmaz, `.env` ve anahtar dosyalarını okumaz.
- "Notlarımda ara" dediğinde seçtiğin not klasöründe arar, notu okur ve yanıtında kullanır.
- Bir dosyayı silmeden önce onay kartı gösterir; onaylarsan dosya çöp kutusuna gider.
- "Web'de ara" düğmesi açıkken gönderdiğin mesaj için kesin arama yapar; yalnız arama sorgusu DuckDuckGo'ya gider. Cevap çıkmazsa en ilgili sonucu açar ve bir kez daha arar; açılan site IP adresini görür. Yine bulamazsa bunu söyler.
- Mesajına bağlantı koyarsan o sayfayı açıp okur. Yerel ağ adreslerini açmaz. Sohbette bir notun okunduysa aramadan ve sayfa açmadan önce sorar.
- Yeni sürüm çıkınca haber verir. Denetim açılışta, günde en çok bir kez GitHub'a bağlanır ve GitHub IP adresini görür; Ayarlar'dan kapatabilirsin.
- Önerilen model [Yıldırım](https://huggingface.co/Aktenak/Kagan-Yildirim-4B)'ı uygulamanın içinden indirir. Qwen, Gemma, Llama ve Ministral de listede; kendi GGUF dosyanı ya da Ollama, LM Studio gibi yerel bir sunucuyu da seçebilirsin.
- İstersen kendi API anahtarınla bulut modeli bağlarsın (OpenAI, Anthropic, Google, OpenRouter, Groq, Mistral, DeepSeek ya da OpenAI uyumlu bir adres). Bulut modeli seçiliyken yazdıkların o servise gider; notların, sen izin vermedikçe gitmez. Anahtar bilgisayarında şifreli saklanır.

## Kurulum

1. [Son sürümden](https://github.com/Aktenak/kagan/releases/latest) `AktenakKagan-0.3.4-kurulum.exe` dosyasını indir ve çalıştır. Yönetici izni gerekmez.
2. Dosya imzalı değil. Windows "bilinmeyen yayıncı" uyarısı gösterirse önce aşağıdaki özeti karşılaştır, sonra **Ek bilgi → Yine de çalıştır** de.
3. İlk açılışta adını, istersen not klasörünü ve modeli seç. Yıldırım yaklaşık 5,3 GB iner.
4. Terminalde kullanmak için kurulumdaki `kagan` kutusunu açık bırak, sonra yeni bir terminalde proje klasörüne gidip `kagan` yaz.

Gerekenler: Windows 10 (1809) ya da 11, 64 bit; model için yaklaşık 6,5 GB boş alan. Ekran kartı yoksa işlemcide çalışır ama yavaştır.

Dosyayı doğrulamak için PowerShell'de çalıştır ve çıkan özeti sürüm sayfasındakiyle karşılaştır:

```powershell
Get-FileHash .\AktenakKagan-0.3.4-kurulum.exe -Algorithm SHA256
```

## Kaynak koddan derleme

Python 3.14 ve [Inno Setup 6](https://jrsoftware.org/isinfo.php) gerekir. `derle.py` llama.cpp motorunu indirip özetini doğrular ve kurulum dosyasını `paket/cikti` klasörüne koyar.

```powershell
git clone https://github.com/Aktenak/kagan.git
cd kagan
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt pyinstaller==6.22.3 pillow
.venv\Scripts\python paket\derle.py
.venv\Scripts\python uygulama.py
```

Katkı göndermeden önce [CONTRIBUTING.md](CONTRIBUTING.md) dosyasını oku.

## Lisans

Uygulama ücretsizdir. İşte de kullanabilirsin, ama onunla rakip ürün çıkaramazsın: [PolyForm Shield 1.0.0](LICENSE.md). Yıldırım modelinin lisansı ayrıdır (CC BY-NC 4.0) ve ticari kullanıma kapalıdır; ticari işte başka bir model seç. Uygulamanın kaynak kodu bu depodadır; Shield bir açık kaynak lisansı değildir, kod "kaynağı görülebilir" diye anılır. Yıldırım'ın eğitim verisi ve kodu burada yoktur. Kullanılan açık kaynak bileşenlerin lisansları uygulamayla birlikte kurulur.

---

## English

Aktenak Kağan is a Turkish AI assistant for Windows that runs on your own computer. No account; with a local model, chats and notes stay on your PC. You can optionally connect a cloud model with your own API key, in which case your messages go to that provider. It searches a notes folder you choose, asks before it moves a file to the recycle bin, can search the web (opening a result or searching once more if the first search does not answer; an opened site sees your IP address), and reads a page when you put its link in your message. The `kagan` terminal command answers questions about the folder you open it in; it only reads files. At startup, at most once a day, it checks GitHub for a new version (GitHub sees your IP address); you can turn this off in Settings. The interface is Turkish only for now.

0.3.4 is a trial release, tested so far on a single PC with an NVIDIA card. The installer is not code-signed, so Windows may show an "unknown publisher" warning: compare the SHA-256 on the [release page](https://github.com/Aktenak/kagan/releases/latest) first. Free to use, including at work, but not to build a competing product: [PolyForm Shield 1.0.0](LICENSE.md). The Yıldırım model is licensed separately (CC BY-NC 4.0, no commercial use), so pick another model for commercial work. The app's source code is in this repository. It is source-available, not open source; Yıldırım's training data and code are not included.
