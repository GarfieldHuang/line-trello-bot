"""用 ChatGPT 帳號登入，取得一份新的 refresh token 交給 bot。

流程與 my-agent 的 agent/auth.py 相同（OAuth 2.0 PKCE），但只用 Python 內建模組，
不需要 my-agent 的虛擬環境。

    py login_chatgpt.py

會開瀏覽器讓你登入並授權，完成後把 refresh token 複製到剪貼簿，
畫面只顯示長度與開頭四碼。token 不會存到電腦上 —— 這份只給 bot 用，
電腦上沒有副本，就不會有別的程式把它換發掉、讓 bot 那份失效。
"""
import base64
import hashlib
import http.server
import json
import secrets
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"   # 與 my-agent 相同
AUTH_URL = "https://auth.openai.com/oauth/authorize"
TOKEN_URL = "https://auth.openai.com/oauth/token"
PORT = 1455
REDIRECT_URI = f"http://localhost:{PORT}/auth/callback"   # 必須跟 client_id 登記的一致
SCOPE = "openid profile email offline_access"
TIMEOUT_SEC = 300


def ssl_context():
    # 公司 proxy 會攔截 TLS；truststore 讓 Python 用 Windows 憑證存放區。
    # 沒裝的話，Windows 上的預設 context 也會載入系統憑證，多數情況一樣能用。
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return ssl.create_default_context()


def pkce_pair():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def wait_for_code(state):
    result = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if not self.path.startswith("/auth/callback"):
                self.send_response(404); self.end_headers(); return
            if "code" in result:
                pass   # 已經拿到授權碼，後續的重複請求只回結果頁
            elif q.get("state", [""])[0] != state:
                result["error"] = "state 不符，可能不是這次發起的登入"
            elif "code" in q:
                result["code"] = q["code"][0]
            else:
                result["error"] = q.get("error_description", q.get("error", ["沒有收到授權碼"]))[0]
            ok = "code" in result
            body = ("<h2 style='font-family:sans-serif;text-align:center;padding-top:20vh'>"
                    + ("✓ 登入完成，可以關掉這個分頁了。" if ok else "✗ 登入失敗：" + result.get("error", ""))
                    + "</h2>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
            # 瀏覽器常對同一網址再發一次請求（預先載入、重新整理）。收到後多留幾秒，
            # 讓後續請求也看到結果頁，而不是「拒絕連線」讓人以為失敗了
            done.set()

        def log_message(self, *a):
            pass

    # HTTPServer 預設開 SO_REUSEADDR，在 Windows 上會讓兩個程式同時「成功」監聽同一個埠，
    # 瀏覽器的回呼就可能被先開的那個接走。關掉它，埠被占用時才會真的報錯。
    class ExclusiveServer(http.server.HTTPServer):
        allow_reuse_address = False

    try:
        server = ExclusiveServer(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"埠 {PORT} 被占用，通常是 my-agent 還在背景等待登入（pythonw.exe）。\n"
                 "請到工作管理員的「詳細資料」結束 pythonw.exe，或執行：\n"
                 "  taskkill /IM pythonw.exe /F\n"
                 "然後再重跑一次。")

    threading.Thread(target=server.serve_forever, daemon=True).start()
    done.wait(TIMEOUT_SEC)
    if done.is_set():
        time.sleep(5)   # 多留幾秒接住瀏覽器的重複請求
    server.shutdown()
    server.server_close()
    return result


def exchange(code, verifier):
    data = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "code_verifier": verifier,
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=data,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30, context=ssl_context()) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"換取 token 失敗 HTTP {e.code}：{e.read().decode('utf-8', 'replace')[:300]}")
    except urllib.error.URLError as e:
        sys.exit(f"連不到 auth.openai.com：{e.reason}\n"
                 "若是憑證錯誤，先執行：py -m pip install truststore")


def to_clipboard(text):
    try:
        return subprocess.run("clip", input=text.encode("utf-8"), shell=True).returncode == 0
    except Exception:
        return False


def main():
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "id_token_add_organizations": "true",
        "codex_cli_simplified_flow": "true",
        "originator": "my-agent",
    })

    print("正在開啟瀏覽器，請用公司的 ChatGPT 帳號登入並授權。")
    print("瀏覽器沒有自動開啟的話，手動貼上這個網址：\n\n  " + url + "\n")
    webbrowser.open(url)

    result = wait_for_code(state)
    if "code" not in result:
        sys.exit("登入沒有完成：" + result.get("error", f"{TIMEOUT_SEC // 60} 分鐘內沒有收到回應"))

    token = exchange(result["code"], verifier)
    rt = token.get("refresh_token")
    if not rt:
        sys.exit("回應裡沒有 refresh_token，授權範圍可能少了 offline_access。")

    print(f"登入成功。refresh_token 長度 {len(rt)}，開頭 {rt[:4]}…（僅供核對）")
    if to_clipboard(rt):
        print("\n已複製到剪貼簿。到 Apps Script 的指令碼屬性，把 OPENAI_REFRESH_TOKEN 換成剪貼簿內容。")
    else:
        sys.exit("複製到剪貼簿失敗。")
    print("這份 token 沒有存在電腦上，只有 bot 會用到。")


if __name__ == "__main__":
    main()
