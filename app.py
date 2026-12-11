import io
import json
import os
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

from flask import Flask, request, render_template, jsonify
import requests
from requests.exceptions import RequestException

app = Flask(__name__)

# --- Batas keamanan untuk upload ZIP ---
MAX_ZIP_SIZE_BYTES = 10 * 1024 * 1024      # 10 MB ZIP
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024      # 5 MB per file di dalam ZIP
MAX_TOTAL_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB total setelah ekstrak (anti zip-bomb)
MAX_FILES_IN_ZIP = 100                      # Maksimal 50 file per ZIP
MAX_CONCURRENT_WORKERS = 3                 # Paralelisme terbatas agar tidak kena rate-limit

# --- Konstanta dari logika nf-token-generator ---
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
# -------------------------------------------------


def parse_cookie_content(content: str) -> dict:
    """Mem-parsing konten cookie (JSON, Netscape, atau string mentah)."""
    content = content.strip()
    cookies = {}

    # 1. JSON (array objek dari EditThisCookie, dll.)
    try:
        data = json.loads(content)
        if isinstance(data, list):
            for cookie in data:
                name = cookie.get("name")
                value = cookie.get("value")
                if name and value is not None:
                    cookies[name] = value
            if cookies:
                return cookies
    except json.JSONDecodeError:
        pass

    # 2. Netscape (tab-separated)
    for line in content.splitlines():
        line = line.strip()
        if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            cookies[parts[5]] = parts[6]
    if cookies:
        return cookies

    # 3. String mentah "key=value; key2=value2"
    for pair in content.split(";"):
        if "=" in pair:
            key, value = pair.split("=", 1)
            cookies[key.strip()] = value.strip()

    return cookies


def fetch_nftoken_from_cookies(cookies: dict) -> str | None:
    """Mengambil NFToken dari API Netflix."""
    netflix_id = cookies.get("NetflixId")
    if not netflix_id:
        return None

    session = requests.Session()
    session.cookies.set("NetflixId", urllib.parse.unquote(netflix_id), domain=".netflix.com")
    session.headers.update(NFTOKEN_BASE_HEADERS)

    try:
        response = session.get(
            NFTOKEN_API_URL,
            params=NFTOKEN_QUERY_PARAMS,
            timeout=15,
            verify=False,
        )
        if response.status_code == 200:
            data = response.json()
            token = (
                (data.get("value") or {})
                .get("account", {})
                .get("token", {})
                .get("default", {})
                .get("token")
            )
            return token
    except (RequestException, json.JSONDecodeError, KeyError) as e:
        print(f"[ERROR] fetch_nftoken: {e}")
    finally:
        session.close()

    return None


def process_cookie_content(content: str, filename: str) -> dict:
    """
    Memproses satu konten cookie dan mengembalikan dict hasil.
    Digunakan baik untuk upload tunggal maupun isi file ZIP.
    """
    try:
        cookies = parse_cookie_content(content)
        if not cookies:
            return {"filename": filename, "error": "Tidak ada cookie valid ditemukan."}

        if "NetflixId" not in cookies:
            return {"filename": filename, "error": "Cookie 'NetflixId' tidak ditemukan."}

        nftoken = fetch_nftoken_from_cookies(cookies)
        if nftoken:
            return {
                "filename": filename,
                "nftoken_link": f"https://www.netflix.com/?nftoken={nftoken}",
            }
        return {
            "filename": filename,
            "error": "Gagal mendapatkan NFToken (cookie mungkin kedaluwarsa/tidak valid).",
        }
    except Exception as e:
        return {"filename": filename, "error": f"Kesalahan internal: {str(e)}"}


def extract_cookie_files_from_zip(zip_bytes: bytes) -> list[tuple[str, str]]:
    """
    Mengekstrak file .txt/.json dari ZIP dalam memori.
    Mengembalikan list of (filename, content_string).
    Melempar ValueError jika ada pelanggaran batas keamanan.
    """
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
            # Skip file sistem/meta
            normalized = info.filename.replace("\\", "/")
            base = os.path.basename(normalized)
            if not base or base.startswith(".") or normalized.startswith("__MACOSX/"):
                continue
            if not base.lower().endswith((".txt", ".json")):
                continue

            # Cek per-file
            if info.file_size > MAX_FILE_SIZE_BYTES:
                continue  # skip file terlalu besar

            total_uncompressed += info.file_size
            if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise ValueError(
                    f"Total ukuran file di dalam ZIP melebihi batas "
                    f"{MAX_TOTAL_UNCOMPRESSED_BYTES // (1024*1024)} MB."
                )

            candidates.append(info)

        if not candidates:
            raise ValueError("Tidak ada file .txt atau .json yang ditemukan di dalam ZIP.")

        if len(candidates) > MAX_FILES_IN_ZIP:
            raise ValueError(
                f"Jumlah file di dalam ZIP ({len(candidates)}) melebihi batas "
                f"maksimal {MAX_FILES_IN_ZIP} file."
            )

        # Baca isi semua file
        extracted = []
        for info in candidates:
            try:
                raw = zf.read(info.filename)
                text = raw.decode("utf-8", errors="ignore")
                # Gunakan nama file lengkap di ZIP agar terlihat asalnya
                extracted.append((info.filename, text))
            except Exception as e:
                extracted.append((info.filename, ""))  # akan jadi error di proses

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
                return jsonify({
                    "error": f"File ZIP terlalu besar (maksimal {MAX_ZIP_SIZE_BYTES // (1024*1024)} MB)."
                }), 400

            try:
                tasks = extract_cookie_files_from_zip(zip_bytes)
            except ValueError as e:
                return jsonify({"error": str(e)}), 400

            # Proses paralel dengan worker terbatas
            results = []
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_WORKERS) as executor:
                future_map = {
                    executor.submit(process_cookie_content, content, fname): fname
                    for fname, content in tasks
                }
                for future in as_completed(future_map):
                    results.append(future.result())

            # Urutkan sesuai nama file agar konsisten
            results.sort(key=lambda r: r["filename"])

            success_count = sum(1 for r in results if "nftoken_link" in r)
            return jsonify({
                "mode": "zip",
                "total": len(results),
                "success": success_count,
                "failed": len(results) - success_count,
                "results": results,
            })

        # ============ MODE FILE TUNGGAL ============
        try:
            content = file.read().decode("utf-8", errors="ignore")
            result = process_cookie_content(content, file.filename)

            if "error" in result:
                return jsonify({"error": result["error"]}), 400

            return jsonify({"nftoken_link": result["nftoken_link"]})
        except Exception as e:
            return jsonify({"error": f"Terjadi kesalahan internal: {str(e)}"}), 500

    return render_template("index.html")


# Vercel akan otomatis mendeteksi variabel 'app' sebagai entrypoint WSGI.
