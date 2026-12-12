import io
import json
import os
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

from flask import Flask, request, render_template, jsonify, send_file
import requests
from requests.exceptions import RequestException

app = Flask(__name__)

# --- Batas keamanan untuk upload ZIP ---
MAX_ZIP_SIZE_BYTES = 10 * 1024 * 1024
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_FILES_IN_ZIP = 100
MAX_CONCURRENT_WORKERS = 3  # Jangan terlalu tinggi agar tidak kena rate-limit Netflix

# --- Konstanta API Netflix (Mobile API) ---
NFTOKEN_API_URL = "https://ios.prod.ftl.netflix.com/iosui/user/15.48"
NFTOKEN_QUERY_PARAMS = {
    "appVersion": "15.48.1",
    "config": '{"gamesInTrailersEnabled":"false","isTrailersEvidenceEnabled":"false","cdsMyListSortEnabled":"true","kidsBillboardEnabled":"true","addHorizontalBoxArtToVideoSummariesEnabled":"false","skOverlayTestEnabled":"false","homeFeedTestTVMovieListsEnabled":"false","baselineOnIpadEnabled":"true","trailersVideoIdLoggingFixEnabled":"true","postPlayPreviewsEnabled":"false","bypassContextualAssetsEnabled":"false","roarEnabled":"false","useSeason1AltLabelEnabled":"false","disableCDSSearchPaginationSectionKinds":["searchVideoCarousel"],"cdsSearchHorizontalPaginationEnabled":"true","searchPreQueryGamesEnabled":"true","kidsMyListEnabled":"true","billboardEnabled":"true","useCDSGalleryEnabled":"true","contentWarningEnabled":"true","videosInPopularGamesEnabled":"true","avifFormatEnabled":"false","sharksEnabled":"true"}',
    "device_type": "NFAPPL-02-",
    "esn": "NFAPPL-02-IPHONE8%3D1-PXA-02026U9VV5O8AUKEAEO8PUJETCGDD4PQRI9DEB3MDLEMD0EACM4CS78LMD334MN3MQ3NMJ8SU9O9MVGS6BJCURM1PH1MUTGDPF4S4200",
    "idiom": "phone",
    "iosVersion": "15.8.5",
    "isTablet": "false",
    "languages": "en-US",
    "locale": "en-US",
    "maxDeviceWidth": "375",
    "model": "saget",
    "modelType": "IPHONE8-1",
    "odpAware": "true",
    "path": '["account","token","default"]',
    "pathFormat": "graph",
    "pixelDensity": "2.0",
    "progressive": "false",
    "responseFormat": "json",
}
NFTOKEN_BASE_HEADERS = {
    "User-Agent": "Argo/15.48.1 (iPhone; iOS 15.8.5; Scale/2.00)",
    "x-netflix.request.attempt": "1",
    "x-netflix.request.client.user.guid": "A4CS633D7VCBPE2GPK2HL4EKOE",
    "x-netflix.context.profile-guid": "A4CS633D7VCBPE2GPK2HL4EKOE",
    "x-netflix.request.routing": '{"path":"/nq/mobile/nqios/~15.48.0/user","control_tag":"iosui_argo"}',
    "x-netflix.context.app-version": "15.48.1",
    "x-netflix.argo.translated": "true",
    "x-netflix.context.form-factor": "phone",
    "x-netflix.context.sdk-version": "2012.4",
    "x-netflix.client.appversion": "15.48.1",
    "x-netflix.context.max-device-width": "375",
    "x-netflix.context.ab-tests": "",
    "x-netflix.context.locales": "en-US",
    "x-netflix.context.top-level-uuid": "90AFE39F-ADF1-4D8A-B33E-528730990FE3",
    "x-netflix.client.iosversion": "15.8.5",
    "accept-language": "en-US;q=1",
    "x-netflix.argo.abtests": "",
    "x-netflix.context.os-version": "15.8.5",
    "x-netflix.request.client.context": '{"appState":"foreground"}',
    "x-netflix.context.ui-flavor": "argo",
    "x-netflix.argo.nfnsm": "9",
    "x-netflix.context.pixel-density": "2.0",
    "x-netflix.request.toplevel.uuid": "90AFE39F-ADF1-4D8A-B33E-528730990FE3",
    "x-netflix.request.client.timezoneid": "Asia/Jakarta",
}

# --- Konstanta Web Netflix (Untuk Verifikasi Ganda) ---
WEB_CHECK_URL = "https://www.netflix.com/browse"
WEB_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
# -------------------------------------------------


def parse_cookie_content(content: str) -> dict:
    """Mem-parsing konten cookie dan membersihkan karakter aneh (non-ASCII)."""
    content = content.strip()
    cookies = {}

    def clean_text(text):
        # Hapus karakter aneh (seperti kutip miring) yang bikin error latin-1
        if not isinstance(text, str):
            return text
        return text.encode("ascii", "ignore").decode("ascii")

    # 1. JSON (array objek)
    try:
        data = json.loads(content)
        if isinstance(data, list):
            for cookie in data:
                name = cookie.get("name")
                value = cookie.get("value")
                if name and value is not None:
                    cookies[clean_text(name)] = clean_text(value)
            if cookies:
                return cookies
    except json.JSONDecodeError:
        pass

    # 2. Netscape
    for line in content.splitlines():
        line = line.strip()
        if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            cookies[clean_text(parts[5])] = clean_text(parts[6])
    if cookies:
        return cookies

    # 3. String mentah "key=value; key2=value2"
    for pair in content.split(";"):
        if "=" in pair:
            key, value = pair.split("=", 1)
            cookies[clean_text(key.strip())] = clean_text(value.strip())

    return cookies

 def check_cookie_validity(cookies: dict) -> tuple[bool, str]:
    """
    Verifikasi Ganda:
    1. Cek API Mobile (NFToken).
    2. Cek Web (Membaca HTML untuk mendeteksi Login, Hold Pay, atau Suspend).
    Mengembalikan (Status, Alasan).
    """
    netflix_id = cookies.get("NetflixId")
    secure_netflix_id = cookies.get("SecureNetflixId")
    
    if not netflix_id or not secure_netflix_id:
        return False, "Cookie tidak lengkap"

    # --- FUNGSI BANTUAN BARU ---
    def safe_str(s):
        """Memastikan string hanya berisi karakter yang aman untuk HTTP (latin-1)."""
        if not isinstance(s, str):
            s = str(s)
        # Abaikan karakter aneh yang tidak bisa dibaca latin-1 (seperti ’)
        return s.encode('latin-1', 'ignore').decode('latin-1')
    # ---------------------------

    # ==========================================
    # LANGKAH 1: Verifikasi API Mobile (NFToken)
    # ==========================================
    session_mobile = requests.Session()
    
    # Bersihkan nilai cookie sebelum dimasukkan ke session
    safe_nid = safe_str(urllib.parse.unquote(netflix_id))
    safe_snid = safe_str(urllib.parse.unquote(secure_netflix_id))
    
    session_mobile.cookies.set("NetflixId", safe_nid, domain=".netflix.com")
    session_mobile.cookies.set("SecureNetflixId", safe_snid, domain=".netflix.com")
    session_mobile.headers.update(NFTOKEN_BASE_HEADERS)

    try:
        response = session_mobile.get(
            NFTOKEN_API_URL,
            params=NFTOKEN_QUERY_PARAMS,
            timeout=10,
            verify=False,
        )
        if response.status_code != 200:
            return False, "Gagal API (HTTP Error)"
        data = response.json()
        token = (
            (data.get("value") or {})
            .get("account", {})
            .get("token", {})
            .get("default", {})
            .get("token")
        )
        if not token:
            return False, "Gagal generate token (Cookie mati)"
    except (RequestException, json.JSONDecodeError, KeyError):
        return False, "Gagal API (Request Error)"
    finally:
        session_mobile.close()

    # ==========================================
    # LANGKAH 2: Verifikasi Web & Deteksi Hold Pay
    # ==========================================
    session_web = requests.Session()
    for k, v in cookies.items():
        # Bersihkan setiap cookie yang akan dimasukkan ke Web Session
        safe_v = safe_str(urllib.parse.unquote(v))
        session_web.cookies.set(k, safe_v, domain=".netflix.com")
        
    session_web.headers.update(WEB_HEADERS)

    try:
        web_resp = session_web.get(WEB_CHECK_URL, timeout=10, allow_redirects=True)
        
        # Cek 1: Jika redirect ke login
        if "login" in web_resp.url.lower():
            return False, "Cookie mati (Redirect ke Login)"
            
        # Cek 2: Deteksi Hold Pay dari HTML
        html_lower = web_resp.text.lower()
        
        # Daftar kata kunci peringatan tagihan Netflix
        hold_keywords = [
            "update your payment information",
            "unable to process your last payment",
            "perbarui informasi pembayaran",
            "add a payment method",
            "your account is on hold",
            "akun anda ditangguhkan"
        ]
        
        for keyword in hold_keywords:
            if keyword in html_lower:
                return False, "Hold Pay (Tagihan belum dibayar)"

        # Cek 3: Jika redirect ke halaman billing/account (indikasi diblokir)
        if "billing" in web_resp.url.lower() or "yourAccount" in web_resp.url.lower():
             return False, "Hold Pay / Suspend"
             
        # Jika lolos semua pengecekan dan status 200
        if web_resp.status_code == 200:
            return True, "Valid"
            
    except RequestException:
        return False, "Gagal cek Web"
    finally:
        session_web.close()

    return False, "Tidak diketahui"

def process_cookie_content(content: str, filename: str) -> dict:
    """
    Memproses satu konten cookie dan mengembalikan status validasi.
    Jika valid, mengembalikan string "name1=value1;name2=value2".
    """
    try:
        cookies = parse_cookie_content(content)
        if not cookies:
            return {"filename": filename, "valid": False, "error": "Tidak ada cookie valid."}
        
        if "NetflixId" not in cookies or "SecureNetflixId" not in cookies:
            return {"filename": filename, "valid": False, "error": "Cookie NetflixId/SecureNetflixId tidak lengkap."}

        # Jalankan pengecekan ganda
        is_valid, reason = check_cookie_validity(cookies)
        
        if is_valid:
            # Ubah dictionary cookie menjadi format string dipisahkan titik koma
            cookie_string = ";".join(f"{k}={v}" for k, v in cookies.items())
            return {"filename": filename, "valid": True, "cookie_string": cookie_string, "status": reason}
        else:
            return {"filename": filename, "valid": False, "error": reason}
            
    except Exception as e:
        return {"filename": filename, "valid": False, "error": f"Error: {str(e)}"}


def extract_cookie_files_from_zip(zip_bytes: bytes) -> list[tuple[str, str]]:
    """Ekstrak file .txt/.json dari ZIP."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise ValueError("File ZIP tidak valid atau rusak.")

    with zf:
        candidates = []
        total_uncompressed = 0

        for info in zf.infolist():
            if info.is_dir():
                continue
            normalized = info.filename.replace("\\", "/")
            base = os.path.basename(normalized)
            if not base or base.startswith(".") or normalized.startswith("__MACOSX/"):
                continue
            if not base.lower().endswith((".txt", ".json")):
                continue

            if info.file_size > MAX_FILE_SIZE_BYTES:
                continue

            total_uncompressed += info.file_size
            if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise ValueError(f"Total ukuran file melebihi batas {MAX_TOTAL_UNCOMPRESSED_BYTES // (1024*1024)} MB.")

            candidates.append(info)

        if not candidates:
            raise ValueError("Tidak ada file .txt atau .json di dalam ZIP.")

        if len(candidates) > MAX_FILES_IN_ZIP:
            raise ValueError(f"Jumlah file ({len(candidates)}) melebihi batas maksimal {MAX_FILES_IN_ZIP}.")

        extracted = []
        for info in candidates:
            try:
                raw = zf.read(info.filename)
                text = raw.decode("utf-8", errors="ignore")
                extracted.append((info.filename, text))
            except Exception:
                extracted.append((info.filename, ""))

        return extracted


# --------------------------- ROUTES ---------------------------

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        if "cookie_file" not in request.files:
            return jsonify({"error": "Tidak ada file yang diunggah."}), 400

        file = request.files["cookie_file"]
        if not file.filename:
            return jsonify({"error": "Nama file kosong."}), 400

        filename_lower = file.filename.lower()

        # ============ MODE ZIP ============
        if filename_lower.endswith(".zip"):
            zip_bytes = file.read()
            if len(zip_bytes) > MAX_ZIP_SIZE_BYTES:
                return jsonify({"error": f"File ZIP terlalu besar (maks {MAX_ZIP_SIZE_BYTES // (1024*1024)} MB)."}), 400

            try:
                tasks = extract_cookie_files_from_zip(zip_bytes)
            except ValueError as e:
                return jsonify({"error": str(e)}), 400

            results = []
            # Proses paralel
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_WORKERS) as executor:
                future_map = {
                    executor.submit(process_cookie_content, content, fname): fname
                    for fname, content in tasks
                }
                for future in as_completed(future_map):
                    results.append(future.result())

            results.sort(key=lambda r: r["filename"])

            # Kumpulkan yang valid menjadi list of strings
            valid_cookie_strings = []
            for r in results:
                if r["valid"] and "cookie_string" in r:
                    valid_cookie_strings.append(r["cookie_string"])

            # Simpan ke /tmp untuk diunduh
            tmp_path = "/tmp/valid_cookies.json"
            try:
                with open(tmp_path, "w", encoding="utf-8") as f:
                    # Format yang diminta: Array of strings
                    json.dump(valid_cookie_strings, f, indent=2, ensure_ascii=False)
                download_available = True
            except Exception as e:
                download_available = False
                print(f"Gagal menyimpan file sementara: {e}")

            success_count = len(valid_cookie_strings)
            return jsonify({
                "mode": "zip",
                "total": len(results),
                "success": success_count,
                "failed": len(results) - success_count,
                "results": results,
                "download_available": download_available,
                "download_url": "/download-cookies" if download_available else None,
            })

        # ============ MODE FILE TUNGGAL ============
        try:
            content = file.read().decode("utf-8", errors="ignore")
            result = process_cookie_content(content, file.filename)

            if not result["valid"]:
                return jsonify({"error": result.get("error", "Cookie tidak valid.")}), 400

            return jsonify({"valid": True, "message": "Cookie valid, bisa generate NFToken & login Web."})
        except Exception as e:
            return jsonify({"error": f"Terjadi kesalahan internal: {str(e)}"}), 500

    return render_template("index.html")


@app.route("/download-cookies")
def download_cookies():
    tmp_path = "/tmp/valid_cookies.json"
    if not os.path.exists(tmp_path):
        return jsonify({"error": "File tidak ditemukan. Silakan proses ulang."}), 404
    return send_file(tmp_path, as_attachment=True, download_name="cookies.json", mimetype="application/json")

# Untuk Vercel, tidak perlu app.run()
