import os
import json
import re
import urllib.parse
from flask import Flask, request, render_template, jsonify
import requests

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# --- Konstanta dari skrip asli (disederhanakan) ---
API_URL = "https://ios.prod.ftl.netflix.com/iosui/user/15.48"
# ... (Parameter QUERY_PARAMS dan BASE_HEADERS dapat disalin dari file nf-token-generator.py)[reference:1]

def parse_cookie_file(filepath):
    """Membaca dan mem-parsing file cookie (mendukung JSON, Netscape, atau string mentah)."""
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read().strip()

    # Coba parsing sebagai JSON
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    # Coba parsing sebagai format Netscape
    cookies = {}
    for line in content.splitlines():
        if line.startswith('#') or not line.strip():
            continue
        parts = line.split('\t')
        if len(parts) >= 7:
            cookies[parts[5]] = parts[6]
    
    # Jika bukan Netscape, anggap sebagai string mentah "key=value; key2=value2"
    if not cookies:
        for pair in content.split(';'):
            if '=' in pair:
                key, value = pair.split('=', 1)
                cookies[key.strip()] = value.strip()
    return cookies

def generate_nftoken(cookies):
    """Fungsi inti untuk mendapatkan NFToken dari cookie."""
    # Ekstrak cookie yang diperlukan
    netflix_id = cookies.get('NetflixId')
    secure_netflix_id = cookies.get('SecureNetflixId')
    
    if not netflix_id or not secure_netflix_id:
        return None, "Cookie NetflixId atau SecureNetflixId tidak ditemukan."

    # Siapkan session requests
    session = requests.Session()
    # Set cookie ke session (contoh sederhana, Anda mungkin perlu menyesuaikan domain)
    session.cookies.set('NetflixId', urllib.parse.unquote(netflix_id), domain='.netflix.com')
    session.cookies.set('SecureNetflixId', secure_netflix_id, domain='.netflix.com')
    
    # ... (Logika pengiriman request ke API Netflix menggunakan API_URL, QUERY_PARAMS, dan BASE_HEADERS dari skrip asli)[reference:2]
    # Contoh:
    # response = session.get(API_URL, params=QUERY_PARAMS, headers=BASE_HEADERS)
    # if response.status_code == 200:
    #     data = response.json()
    #     token = data.get('data', {}).get('createAutoLoginToken')
    #     if token:
    #         return f"https://www.netflix.com/?nftoken={token}", None
    
    # Placeholder: Ganti dengan logika request yang sebenarnya
    return "https://www.netflix.com/?nftoken=PLACEHOLDER_TOKEN", None

@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        if 'cookie_file' not in request.files:
            return jsonify({"error": "Tidak ada file yang diunggah."}), 400
        
        file = request.files['cookie_file']
        if file.filename == '':
            return jsonify({"error": "Nama file kosong."}), 400

        # Simpan file sementara
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
        file.save(filepath)

        try:
            cookies = parse_cookie_file(filepath)
            nftoken_link, error = generate_nftoken(cookies)
            
            if error:
                return jsonify({"error": error}), 400
            
            return jsonify({"nftoken_link": nftoken_link})
        finally:
            # Hapus file setelah diproses
            os.remove(filepath)

    return render_template('index.html')

if __name__ == '__main__':
    app.run(debug=True)
