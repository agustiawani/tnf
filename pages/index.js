// pages/index.js
import { useState, useRef } from 'react';
import Head from 'next/head';
import JSZip from 'jszip';

export default function CookieSplitter() {
  const [file, setFile] = useState(null);
  const [cookies, setCookies] = useState([]);
  const [tokens, setTokens] = useState([]);
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState({ show: false, message: '', type: 'success' });
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef(null);

  const showToast = (message, type = 'success') => {
    setToast({ show: true, message, type });
    setTimeout(() => setToast({ show: false, message: '', type: 'success' }), 3500);
  };

  // =====================================================
  // PARSER: Ekstrak cookie & token dari output NF-CHECK
  // =====================================================
  const parseContent = (content) => {
    const lines = content.split(/\r?\n/);
    const foundCookies = [];
    const foundTokens = [];

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];

      // --- Deteksi baris COOKIE ---
      // Format: nfvdid=...;NetflixId=...;SecureNetflixId=...
      if (
        line.includes('nfvdid=') &&
        line.includes('NetflixId=') &&
        line.includes('SecureNetflixId=')
      ) {
        const trimmed = line.trim();
        if (!foundCookies.includes(trimmed)) {
          foundCookies.push(trimmed);
        }
        continue;
      }

      // --- Deteksi baris TOKEN ---
      // Format: 🔐 TOKEN: BgiQvuvcAxLC...
      const tokenMatch = line.match(/🔐\s*TOKEN\s*:\s*(\S+)/i);
      if (tokenMatch && tokenMatch[1]) {
        const token = tokenMatch[1].trim();
        if (!foundTokens.includes(token)) {
          foundTokens.push(token);
        }
      }
    }

    return { cookies: foundCookies, tokens: foundTokens };
  };

  // =====================================================
  // HANDLE FILE
  // =====================================================
  const handleFile = (selectedFile) => {
    if (!selectedFile) return;

    if (!selectedFile.name.endsWith('.txt')) {
      showToast('File harus berformat .txt', 'error');
      return;
    }

    setFile(selectedFile);
    const reader = new FileReader();

    reader.onload = (e) => {
      const content = e.target.result;
      const { cookies: c, tokens: t } = parseContent(content);

      if (c.length === 0 && t.length === 0) {
        showToast('Tidak ada cookie atau token yang terdeteksi.', 'error');
        setCookies([]);
        setTokens([]);
        return;
      }

      setCookies(c);
      setTokens(t);
      showToast(
        `✅ Terdeteksi ${c.length} cookie & ${t.length} token!`,
        'success'
      );
    };

    reader.readAsText(selectedFile);
  };

  const handleDrag = (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      setDragActive(false);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFile(e.dataTransfer.files[0]);
    }
  };

  // =====================================================
  // DOWNLOAD ZIP
  // =====================================================
  const handleDownloadZip = async () => {
    if (cookies.length === 0 && tokens.length === 0) {
      showToast('Tidak ada data untuk diunduh.', 'error');
      return;
    }

    setLoading(true);

    try {
      const zip = new JSZip();

      if (cookies.length > 0) {
        const cookieFolder = zip.folder('cookies');
        cookies.forEach((item, index) => {
          const filename = `cookie-${String(index + 1).padStart(3, '0')}.txt`;
          cookieFolder.file(filename, item);
        });
      }

      if (tokens.length > 0) {
        const tokenFolder = zip.folder('tokens');
        tokens.forEach((item, index) => {
          const filename = `token-${String(index + 1).padStart(3, '0')}.txt`;
          tokenFolder.file(filename, item);
        });
      }

      const blob = await zip.generateAsync({ type: 'blob' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `split-${Date.now()}.zip`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);

      showToast(
        `✅ ZIP berhasil dibuat (${cookies.length} cookie + ${tokens.length} token)!`,
        'success'
      );
    } catch (err) {
      console.error(err);
      showToast('Gagal membuat ZIP. Coba lagi.', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleReset = () => {
    setFile(null);
    setCookies([]);
    setTokens([]);
    if (fileInputRef.current) fileInputRef.current.value = '';
    showToast('Data direset.', 'success');
  };

  const totalItems = cookies.length + tokens.length;
  const previewCookies = cookies.slice(0, 3);
  const previewTokens = tokens.slice(0, 3);

  return (
    <>
      <Head>
        <title>Cookie Splitter - Pisahkan Cookie & Token</title>
        <meta
          name="description"
          content="Pisahkan file cookies.txt menjadi beberapa file terpisah dan unduh sebagai ZIP."
        />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
      </Head>

      <main className="container">
        {toast.show && (
          <div className={`toast toast-${toast.type}`}>
            <span className="toast-icon">{toast.type === 'success' ? '✅' : '❌'}</span>
            <span className="toast-message">{toast.message}</span>
          </div>
        )}

        <header>
          <div className="logo">
            <span className="logo-icon">🍪</span>
            <span className="logo-text">Cookie Splitter</span>
          </div>
          <span className="tagline">100% Client-Side</span>
        </header>

        <p className="hint">
          Upload file <code>.txt</code> hasil NF-CHECK atau file cookie biasa. Tools akan
          <strong> otomatis mendeteksi cookie & token</strong> di dalamnya dan memisahkannya
          menjadi file terpisah.
        </p>

        {/* UPLOAD AREA */}
        <div
          className={`upload-area ${dragActive ? 'drag-active' : ''} ${file ? 'has-file' : ''}`}
          onDragEnter={handleDrag}
          onDragLeave={handleDrag}
          onDragOver={handleDrag}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".txt"
            style={{ display: 'none' }}
            onChange={(e) => handleFile(e.target.files[0])}
          />

          {!file ? (
            <>
              <div className="upload-icon">📁</div>
              <div className="upload-title">
                {dragActive ? 'Lepaskan file di sini' : 'Klik atau seret file .txt ke sini'}
              </div>
              <div className="upload-sub">Mendukung format NF-CHECK & cookie biasa</div>
            </>
          ) : (
            <>
              <div className="upload-icon">✅</div>
              <div className="upload-title">{file.name}</div>
              <div className="upload-sub">
                {cookies.length} cookie • {tokens.length} token •{' '}
                {(file.size / 1024).toFixed(2)} KB
              </div>
            </>
          )}
        </div>

        {/* STATISTIK */}
        {totalItems > 0 && (
          <div className="stats-grid">
            <div className="stat-card stat-cookie">
              <div className="stat-icon">🍪</div>
              <div className="stat-count">{cookies.length}</div>
              <div className="stat-label">Cookie</div>
            </div>
            <div className="stat-card stat-token">
              <div className="stat-icon">🔐</div>
              <div className="stat-count">{tokens.length}</div>
              <div className="stat-label">Token</div>
            </div>
            <div className="stat-card stat-total">
              <div className="stat-icon">📦</div>
              <div className="stat-count">{totalItems}</div>
              <div className="stat-label">Total File</div>
            </div>
          </div>
        )}

        {/* PREVIEW COOKIES */}
        {previewCookies.length > 0 && (
          <div className="preview-section">
            <div className="preview-header">
              <span className="preview-title">
                🍪 Pratinjau Cookie ({cookies.length} file)
              </span>
            </div>
            <div className="preview-list">
              {previewCookies.map((item, index) => (
                <div key={index} className="preview-item">
                  <span className="preview-filename">
                    cookies/cookie-{String(index + 1).padStart(3, '0')}.txt
                  </span>
                  <span className="preview-content">
                    {item.length > 100 ? item.slice(0, 100) + '...' : item}
                  </span>
                </div>
              ))}
              {cookies.length > 3 && (
                <div className="preview-more">
                  ... dan {cookies.length - 3} cookie lainnya
                </div>
              )}
            </div>
          </div>
        )}

        {/* PREVIEW TOKENS */}
        {previewTokens.length > 0 && (
          <div className="preview-section">
            <div className="preview-header">
              <span className="preview-title">
                🔐 Pratinjau Token ({tokens.length} file)
              </span>
            </div>
            <div className="preview-list">
              {previewTokens.map((item, index) => (
                <div key={index} className="preview-item">
                  <span className="preview-filename">
                    tokens/token-{String(index + 1).padStart(3, '0')}.txt
                  </span>
                  <span className="preview-content">
                    {item.length > 100 ? item.slice(0, 100) + '...' : item}
                  </span>
                </div>
              ))}
              {tokens.length > 3 && (
                <div className="preview-more">
                  ... dan {tokens.length - 3} token lainnya
                </div>
              )}
            </div>
          </div>
        )}

        {/* ACTIONS */}
        <div className="actions">
          <button
            className="btn-download"
            onClick={handleDownloadZip}
            disabled={loading || totalItems === 0}
          >
            {loading ? (
              <>
                <span className="spinner"></span>
                <span>Membuat ZIP...</span>
              </>
            ) : (
              <>📦 Download ZIP ({totalItems} file)</>
            )}
          </button>

          {file && (
            <button className="btn-reset" onClick={handleReset} disabled={loading}>
              🔄 Reset
            </button>
          )}
        </div>

        <footer>
          <p>
            🔒 Semua proses berjalan di browser Anda — tidak ada file yang diunggah ke server.
          </p>
        </footer>
      </main>

      <style jsx>{`
        * {
          box-sizing: border-box;
          margin: 0;
          padding: 0;
        }

        body {
          background: #0a0a0f;
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
          color: #eaeef2;
          min-height: 100vh;
          display: flex;
          justify-content: center;
          align-items: center;
          padding: clamp(12px, 3vw, 40px);
        }

        .container {
          max-width: 720px;
          width: 100%;
          background: rgba(18, 18, 30, 0.92);
          backdrop-filter: blur(16px);
          -webkit-backdrop-filter: blur(16px);
          border-radius: clamp(20px, 3vw, 32px);
          padding: clamp(16px, 3vw, 36px) clamp(14px, 3vw, 32px);
          border: 1px solid rgba(255, 255, 255, 0.06);
          box-shadow: 0 30px 80px rgba(0, 0, 0, 0.7);
          margin: 0 auto;
        }

        /* TOAST */
        .toast {
          position: fixed;
          top: 20px;
          left: 50%;
          transform: translateX(-50%);
          z-index: 9999;
          padding: 14px 24px;
          border-radius: 12px;
          font-size: 15px;
          font-weight: 500;
          display: flex;
          align-items: center;
          gap: 12px;
          background: rgba(18, 18, 30, 0.95);
          backdrop-filter: blur(12px);
          border: 1px solid rgba(255, 255, 255, 0.08);
          box-shadow: 0 12px 40px rgba(0, 0, 0, 0.6);
          max-width: 90%;
          min-width: 280px;
          justify-content: center;
        }
        .toast-success { border-left: 4px solid #10b981; }
        .toast-error { border-left: 4px solid #ef4444; }
        .toast-icon { font-size: 20px; flex-shrink: 0; }
        .toast-message { color: #eaeef2; word-break: break-word; }

        /* HEADER */
        header {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: center;
          gap: 8px 12px;
          margin-bottom: 20px;
          padding-bottom: 16px;
          border-bottom: 1px solid rgba(255, 255, 255, 0.04);
        }
        .logo { display: flex; align-items: center; gap: 10px; }
        .logo-icon { font-size: 26px; }
        .logo-text {
          font-size: clamp(18px, 3vw, 24px);
          font-weight: 700;
          letter-spacing: 0.5px;
          background: linear-gradient(135deg, #e50914, #f5a623);
          -webkit-background-clip: text;
          -webkit-text-fill-color: transparent;
          background-clip: text;
        }
        .tagline {
          font-size: 11px;
          font-weight: 600;
          color: #9ca3af;
          letter-spacing: 1.5px;
          text-transform: uppercase;
          background: rgba(255, 255, 255, 0.04);
          padding: 4px 12px;
          border-radius: 20px;
          border: 1px solid rgba(255, 255, 255, 0.04);
        }

        /* HINT */
        .hint {
          font-size: clamp(13px, 1.5vw, 14px);
          color: #9ca3af;
          line-height: 1.7;
          margin-bottom: 20px;
        }
        .hint code {
          background: rgba(255, 255, 255, 0.06);
          padding: 2px 6px;
          border-radius: 4px;
          font-size: 12px;
          color: #fcd34d;
        }
        .hint strong { color: #eaeef2; }

        /* UPLOAD */
        .upload-area {
          background: rgba(255, 255, 255, 0.03);
          border: 2px dashed rgba(255, 255, 255, 0.1);
          border-radius: 18px;
          padding: clamp(24px, 5vw, 40px) 20px;
          text-align: center;
          cursor: pointer;
          transition: all 0.25s ease;
          margin-bottom: 20px;
        }
        .upload-area:hover {
          background: rgba(255, 255, 255, 0.05);
          border-color: rgba(229, 9, 20, 0.4);
        }
        .upload-area.drag-active {
          background: rgba(229, 9, 20, 0.08);
          border-color: #e50914;
          transform: scale(1.01);
        }
        .upload-area.has-file {
          border-style: solid;
          border-color: rgba(16, 185, 129, 0.4);
          background: rgba(16, 185, 129, 0.05);
        }
        .upload-icon { font-size: 42px; margin-bottom: 12px; }
        .upload-title {
          font-size: clamp(15px, 2vw, 17px);
          font-weight: 600;
          color: #eaeef2;
          margin-bottom: 4px;
          word-break: break-all;
        }
        .upload-sub { font-size: 13px; color: #6b7280; }

        /* STATS */
        .stats-grid {
          display: grid;
          grid-template-columns: 1fr 1fr 1fr;
          gap: 10px;
          margin-bottom: 20px;
        }
        .stat-card {
          background: rgba(255, 255, 255, 0.03);
          border: 1px solid rgba(255, 255, 255, 0.06);
          border-radius: 12px;
          padding: 14px 10px;
          text-align: center;
          transition: all 0.2s;
        }
        .stat-card:hover { transform: translateY(-2px); }
        .stat-icon { font-size: 22px; margin-bottom: 4px; }
        .stat-count {
          font-size: clamp(20px, 3vw, 26px);
          font-weight: 700;
          color: #eaeef2;
          line-height: 1.2;
        }
        .stat-label {
          font-size: 11px;
          font-weight: 600;
          color: #6b7280;
          text-transform: uppercase;
          letter-spacing: 0.5px;
          margin-top: 2px;
        }
        .stat-cookie .stat-count { color: #fcd34d; }
        .stat-token .stat-count { color: #60a5fa; }
        .stat-total .stat-count { color: #34d399; }

        /* PREVIEW */
        .preview-section {
          background: rgba(255, 255, 255, 0.03);
          border: 1px solid rgba(255, 255, 255, 0.06);
          border-radius: 16px;
          padding: 16px;
          margin-bottom: 16px;
        }
        .preview-header { margin-bottom: 12px; }
        .preview-title { font-size: 14px; font-weight: 600; color: #9ca3af; }
        .preview-list {
          display: flex;
          flex-direction: column;
          gap: 8px;
          max-height: 220px;
          overflow-y: auto;
          padding-right: 4px;
        }
        .preview-item {
          background: rgba(0, 0, 0, 0.25);
          border-radius: 8px;
          padding: 10px 12px;
          font-family: 'SF Mono', 'Fira Code', monospace;
          font-size: 11px;
          display: flex;
          flex-direction: column;
          gap: 4px;
        }
        .preview-filename { color: #60a5fa; font-weight: 600; }
        .preview-content {
          color: #9ca3af;
          word-break: break-all;
          line-height: 1.5;
        }
        .preview-more {
          text-align: center;
          font-size: 12px;
          color: #6b7280;
          padding: 6px 0;
          font-style: italic;
        }

        /* ACTIONS */
        .actions {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .btn-download {
          width: 100%;
          padding: clamp(14px, 2vw, 18px) 24px;
          border: none;
          border-radius: 14px;
          background: linear-gradient(135deg, #e50914, #b20710);
          color: #fff;
          font-size: clamp(15px, 1.8vw, 17px);
          font-weight: 700;
          cursor: pointer;
          transition: all 0.25s ease;
          box-shadow: 0 6px 24px rgba(229, 9, 20, 0.3);
          text-transform: uppercase;
          letter-spacing: 0.5px;
          display: flex;
          align-items: center;
          justify-content: center;
          gap: 10px;
          min-height: 52px;
        }
        .btn-download:hover:not(:disabled) {
          transform: scale(1.01);
          box-shadow: 0 8px 32px rgba(229, 9, 20, 0.45);
        }
        .btn-download:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
        .btn-reset {
          padding: 12px 20px;
          border: none;
          border-radius: 12px;
          background: rgba(255, 255, 255, 0.06);
          color: #eaeef2;
          font-size: 14px;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.2s;
          min-height: 44px;
        }
        .btn-reset:hover:not(:disabled) { background: rgba(255, 255, 255, 0.12); }

        /* SPINNER */
        .spinner {
          display: inline-block;
          width: 18px;
          height: 18px;
          border: 2px solid rgba(255, 255, 255, 0.2);
          border-top-color: #fff;
          border-radius: 50%;
          animation: spin 0.7s linear infinite;
          flex-shrink: 0;
        }
        @keyframes spin { to { transform: rotate(360deg); } }

        /* FOOTER */
        footer {
          margin-top: 24px;
          padding-top: 16px;
          border-top: 1px solid rgba(255, 255, 255, 0.04);
          text-align: center;
        }
        footer p { font-size: 12px; color: #6b7280; line-height: 1.6; }

        /* SCROLLBAR */
        .preview-list::-webkit-scrollbar { width: 4px; }
        .preview-list::-webkit-scrollbar-track { background: transparent; }
        .preview-list::-webkit-scrollbar-thumb {
          background: rgba(255, 255, 255, 0.1);
          border-radius: 4px;
        }

        @media (max-width: 480px) {
          .upload-icon { font-size: 32px; }
          .upload-title { font-size: 14px; }
          .preview-item { font-size: 10px; }
          .stats-grid { gap: 6px; }
          .stat-card { padding: 10px 6px; }
        }
      `}</style>
    </>
  );
}
