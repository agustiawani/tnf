import json
import re
import urllib.parse
from flask import Flask, request, render_template, jsonify
import requests
from requests.exceptions import RequestException

app = Flask(__name__)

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
    """
    Mem-parsing konten file cookie.
    Mendukung format JSON (array objek), Netscape, dan string mentah 'key=value; ...'.
    """
    content = content.strip()
    cookies = {}

    # 1. Coba parsing sebagai JSON (format dari ekstensi seperti EditThisCookie)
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

    # 2. Coba parsing sebagai format Netscape (tab-separated)
    for line in content.splitlines():
        line = line.strip()
        if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            cookies[parts[5]] = parts[6]

    if cookies:
        return cookies

    # 3. Fallback: parsing sebagai string mentah "key=value; key2=value2"
    for pair in content.split(";"):
        if "=" in pair:
            key, value = pair.split("=", 1)
            cookies[key.strip()] = value.strip()

    return cookies


def fetch_nftoken_from_cookies(cookies: dict) -> str | None:
    """
    Mengambil NFToken dari API Netflix menggunakan cookie yang diberikan.
    Mengadaptasi fungsi fetch_nftoken_session dari repositori asli.
    """
    netflix_id = cookies.get("NetflixId")
    if not netflix_id:
        return None

    # Siapkan session requests
    session = requests.Session()
    # Set cookie NetflixId (di-unquote jika perlu)
    netflix_id_unquoted = urllib.parse.unquote(netflix_id)
    session.cookies.set("NetflixId", netflix_id_unquoted, domain=".netflix.com")

    # Set header yang diperlukan
    session.headers.update(NFTOKEN_BASE_HEADERS)

    try:
        response = session.get(
            NFTOKEN_API_URL,
            params=NFTOKEN_QUERY_PARAMS,
            timeout=15,
            verify=False,  # Sesuai dengan skrip asli
        )
        if response.status_code == 200:
            data = response.json()
            # Ekstraksi token sesuai struktur respons
            token = (
                (data.get("value") or {})
                .get("account", {})
                .get("token", {})
                .get("default", {})
                .get("token")
            )
            return token
    except (RequestException, json.JSONDecodeError, KeyError) as e:
        # Log error (bisa disesuaikan)
        print(f"Error fetching NFToken: {e}")
    finally:
        session.close()

    return None


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        if "cookie_file" not in request.files:
            return jsonify({"error": "Tidak ada file yang diunggah."}), 400

        file = request.files["cookie_file"]
        if file.filename == "":
            return jsonify({"error": "Nama file kosong."}), 400

        try:
            # Baca konten file langsung dari stream (tanpa menyimpan ke disk)
            content = file.read().decode("utf-8")
            cookies = parse_cookie_content(content)

            if not cookies:
                return jsonify({"error": "Tidak ada cookie yang valid ditemukan dalam file."}), 400

            # Cek keberadaan cookie wajib
            if "NetflixId" not in cookies:
                return jsonify({"error": "Cookie 'NetflixId' tidak ditemukan. Pastikan file berisi cookie yang benar."}), 400

            # Dapatkan NFToken
            nftoken = fetch_nftoken_from_cookies(cookies)

            if nftoken:
                # Buat link login
                login_link = f"https://www.netflix.com/?nftoken={nftoken}"
                return jsonify({"nftoken_link": login_link})
            else:
                return jsonify({"error": "Gagal mendapatkan NFToken. Cookie mungkin tidak valid atau sudah kedaluwarsa."}), 400

        except Exception as e:
            return jsonify({"error": f"Terjadi kesalahan internal: {str(e)}"}), 500

    # GET request: tampilkan halaman utama
    return render_template("index.html")


# Vercel akan mendeteksi variabel 'app' sebagai WSGI entrypoint.
# Tidak perlu app.run() untuk produksi di Vercel.
