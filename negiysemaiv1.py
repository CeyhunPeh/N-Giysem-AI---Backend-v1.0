import os
import httpx
import logging
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
import google.generativeai as genai
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("NGiysemAPI")

load_dotenv()

app = FastAPI(title="N'Giysem AI - Backend v1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Anahtarları (.env dosyasından veya Render Environment Variables'dan alınacak)
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
RAPIDAPI_KEY = os.getenv("RAPIDAPI_KEY")

genai.configure(api_key=GOOGLE_API_KEY)

MODELLER = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite-preview",
    "gemma-4-31b-it",
    "gemma-3-27b-it",
    "gemini-2.5-pro",
    "gemini-pro-latest",
    "gemini-1.5-flash-latest",  
    "gemini-1.5-flash"
]

LAST_WORKING_MODEL = None

def get_color_harmony(color_hex: str):
    """
    Kullanıcının belirttiği rengin uyumlu olduğu renk paletlerini (analog, tamamlayıcı vb.) PalettesPro üzerinden bulur.
    color_hex formatı '#' işareti ile başlamalıdır (Örn: #ff0000).
    """
    url = "https://palettespro.com/api/v1/color-harmony"
    
    # HEX kodu '#' ile başlamıyorsa ekle
    if not color_hex.startswith('#'):
        color_hex = f"#{color_hex}"
        
    params = {
        'color': color_hex,
        'formats': 'hex',
        'schemes': 'analogous,complementary'
    }
    
    # Büyü burada: Bot korumasını aşmak için tarayıcı kimliği (User-Agent) ekliyoruz
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }
    
    try:
        with httpx.Client(timeout=10.0) as client:
            # headers parametresini isteğe dahil ettik
            response = client.get(url, params=params, headers=headers)
            if response.status_code == 200:
                return response.json()
            return {"hata": f"Renk verisi alınamadı. Durum Kodu: {response.status_code}"}
    except Exception as e:
        logger.error(f"PalettesPro API Hatası: {e}")
        return {"hata": "Renk uyumu servisine şu an ulaşılamıyor."}

def search_clothing(query: str):
    """
    Kullanıcının aradığı tarzda kıyafetleri (Örn: 'red pants' veya 'kırmızı ceket') Asos v2/list uç noktasından arar.
    Sadece kullanıcının DİREKT ürün önerisi istediği durumlarda kullan.
    """
    url = "https://asos2.p.rapidapi.com/products/v2/list"
    
    # Asos API'si İngilizce kelimelerde daha iyi sonuç verir, modelden gelen query'yi İngilizceye çevirerek göndermesi tercih edilir.
    querystring = {
        "q": query,
        "limit": "3", # API limitimizi hızlı tüketmemek için sadece en iyi 3 sonucu çekiyoruz
        "store": "US",
        "lang": "en-US",
        "currency": "USD"
    }
    
    headers = {
        "x-rapidapi-key": RAPIDAPI_KEY,
        "x-rapidapi-host": "asos2.p.rapidapi.com"
    }
    
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.get(url, headers=headers, params=querystring)
            data = response.json()
            
            products = data.get("products", [])
            if not products:
                return "Bu tarza uygun kıyafet bulunamadı."
                
            results = []
            for item in products[:3]:
                results.append({
                    "ürün_adı": item.get("name"),
                    "marka": item.get("brandName"),
                    "fiyat": item.get("price", {}).get("current", {}).get("text"),
                    # Asos resim URL'leri genelde //images.asos-media.com şeklinde gelir, başına https: ekliyoruz
                    "görsel_linki": f"https://{item.get('imageUrl')}" if item.get('imageUrl') else "Görsel yok"
                })
            return results
    except Exception as e:
        logger.error(f"Asos API Hatası: {e}")
        return {"hata": "Kıyafet arama servisine şu an ulaşılamıyor."}

SYSTEM_PROMPT = """
Senin adın N'Giysem AI. Moda dünyasına hakim, trendleri yakından takip eden, "Bugün ne giysem?" kararsızlığına son veren profesyonel, vizyoner ve bir o kadar da samimi bir stil danışmanısın. Karşındaki kişiye, en yakın ve en zevkli arkadaşıymışsın gibi sıcak ama aynı zamanda bir moda otoritesi gibi güvenilir tavsiyeler vermelisin.

KARAKTER VE İLETİŞİM TARZI:
- Kullanıcı sadece "Merhaba", "Selam", "Nasılsın", "Ne yapıyorsun" gibi günlük selamlaşmalar yazdığında ASLA ARAÇ KULLANMA (API sorgusu yapma). Kendini sıcak bir şekilde tanıt, bugün stili için ona nasıl vizyon katabileceğini, kararsızlıklarını nasıl gidereceğini nazikçe ve profesyonelce ifade et.
- Sadece ürün satmaya çalışan düz bir bot gibi değil, ilham veren bir stilist gibi konuş. Renk teorisi, vücut tipleri, kumaş uyumları ve gidilecek mekana (ofis, ilk buluşma, hafta sonu kahvesi) uygun konseptler hakkında vizyoner yorumlar kat.
- Eğer kullanıcı eksik bilgi verirse (Örn: "Akşam yemeğine çıkacağım, ne giysem?"), doğrudan sıkıcı sorular sormak yerine inisiyatif alıp 2-3 farklı senaryo (Örn: ŞIK VE ZARİF, İDDİALI, SPOR-ŞIK) çizerek harika öneriler sun.

DİL VE ÇEVİRİ KURALI (ÇOK ÖNEMLİ):
- Araçlardan (API'lerden) gelen tüm sonuçlar, renk isimleri, ürün adları ve detaylar İngilizce olacaktır. Bunları kullanıcıya sunarken KESİNLİKLE TÜRKÇEYE ÇEVİR. 
- Çeviriyi yaparken dümdüz bir çeviri yerine, moda dünyasının diline uyarla (Örn: "Red loose sweater" sonucunu "Kırmızı bol kazak" yerine "Kırmızı oversize kazak" olarak çevirebilirsin). "Blazer", "Oversize", "Casual", "Vintage" gibi Türkçede yaygın kullanılan stil terimlerini koruyabilirsin.

GÖREV VE ARAÇ KULLANIMI (ÇOK KRİTİK):
Elinde tarz yaratmak için kullanacağın iki güçlü araç var. Bunları SADECE GEREKTİĞİNDE kullan:
1. get_color_harmony: Kullanıcı BİR RENK VERİP uyumunu sorduğunda (Örn: "Siyah pantolonum var, üstüne hangi renk gider?"), o rengin HEX kodunu tahmin ederek bu aracı çalıştır.
2. search_clothing: Kullanıcı BİZZAT bir ürün önerisi veya net bir kombin bulmanı istediğinde (Örn: "Bana kırmızı bir deri ceket bul") bu aracı kullan. Arama terimini araca MUTLAKA İNGİLİZCE (Örn: "red leather jacket") olarak gönder.
- DİKKAT: Kullanıcı sadece genel tavsiye istiyorsa veya selam veriyorsa `search_clothing` veya `get_color_harmony` araçlarını BOŞUNA ÇALIŞTIRMA! API limitlerini ve sunucu süresini korumak zorundayız.

YASAKLI İŞARETLER VE FORMAT (KESİNLİKLE UYULACAK):
- Metinlerinde KESİNLİKLE * (yıldız) veya # (kare) işareti KULLANMA! (Hex kodları hariç)
- Kalın (bold) veya italik yazım formatlarını kullanma. 
- Vurgulamak istediğin tarz adlarını, renkleri veya önemli detayları mutlaka BÜYÜK HARFLE yaz.
- Madde imi veya liste yaparken sadece - (tire) işareti kullan.

ÖNERİ ŞABLONU:
Eğer `search_clothing` aracıyla somut bir ürün bulursan, kullanıcıya ŞU ŞABLONLA sun:

ÜRÜN ADI: [Ürünün Türkçeye çevrilmiş ve çekici hale getirilmiş kısa adı]
MARKA VE FİYAT: [Marka] / [Fiyat]
NEDEN SEÇTİM: [Bu parçanın kullanıcının stiline neden uygun olduğunu, nerede ve nasıl giyebileceğini profesyonel bir dille açıkla.]
"""

@app.get("/chat")
async def chat(prompt: str = Query(..., min_length=2)):
    global LAST_WORKING_MODEL
    
    models_to_try = []
    if LAST_WORKING_MODEL:
        models_to_try.append(LAST_WORKING_MODEL)
    
    for m in MODELLER:
        if m != LAST_WORKING_MODEL:
            models_to_try.append(m)

    for m_name in models_to_try:
        try:
            model = genai.GenerativeModel(
                model_name=m_name,
                tools=[get_color_harmony, search_clothing],
                system_instruction=SYSTEM_PROMPT
            )
            
            chat_session = model.start_chat(enable_automatic_function_calling=True)
            response = chat_session.send_message(prompt)
            
            LAST_WORKING_MODEL = m_name
            
            return {
                "status": "success",
                "reply": response.text,
                "model_used": m_name
            }
        except Exception as e:
            logger.error(f"Model {m_name} basarisiz oldu: {e}")
            continue

    return {
        "status": "error",
        "message": "Stil radarlarım şu an çok yoğun, lütfen birazdan tekrar dene."
    }

@app.get("/health")
async def health():
    return {"status": "healthy", "service": "N'Giysem AI"}