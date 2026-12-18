"""Launch the prebuilt React app and synthetic backend on loopback only."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
import time
from urllib.request import build_opener, ProxyHandler
import webbrowser

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
URL = 'http://ca360.localhost:5174'
LOOPBACK = 'http://127.0.0.1:5174'
API = 'http://127.0.0.1:8010'
os.environ.update(DATABASE_URL='sqlite:///./ca360.db', FRONTEND_URL=URL, CORS_ORIGINS=URL+','+LOOPBACK+',http://localhost:5174',
                  GEMINI_API_KEY='', AI_SERVICE_URL='', DEMO_MODE='true')

def setup():
    if sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix:
        raise SystemExit('Use Python 3.12 and follow READ-ME.txt.')
    marker = Path(sys.prefix) / 'ca360-installed'
    digest = hashlib.sha256(Path('requirements-demo.txt').read_bytes()).hexdigest()
    if not marker.is_file() or marker.read_text() != digest:
        print('First launch requires internet. Installing packages in this folder only.',flush=True)
        subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check',
                        '--only-binary=:all:','-r','requirements-demo.txt'],check=True)
        marker.write_text(digest)

def run():
    setup()
    import uvicorn
    from fastapi import FastAPI
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    if not Path("site/index.html").exists():
        import shutil
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("Install Node.js with npm for source builds.")
        os.environ.update(VITE_API_BASE_URL=API, VITE_DEMO_MODE="true")
        subprocess.run([npm,"ci"], check=True)
        subprocess.run([npm,"run","build","--","--outDir","site"], check=True)
    from app.backend.main import app
    site = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    if "--adaption" in sys.argv:
        from getpass import getpass
        import importlib.util
        if not importlib.util.find_spec("adaption"):
            raise SystemExit("Install the optional adaption SDK in .venv first.")
        model = input("Enabled Adaption model ID: ").strip()
        key = getpass("Adaption API key (hidden, this session only): ").strip()
        if not (key and model):
            raise SystemExit("Missing model or key. Restart without --adaption for offline mode.")
        os.environ.update(ADAPTION_MODEL=model, ADAPTION_API_KEY=key, ALLOW_SYNTHETIC_CLOUD="yes")
        sys.path.insert(0,str(ROOT/"ai-service"))
        import reviewer
        from app.ai import llm
        llm.demo_reviewer = reviewer
    site.mount('/assets', StaticFiles(directory='site/assets'))
    @site.get('/')
    @site.get('/app')
    @site.get('/app/{page:path}')
    def page():
        return FileResponse('site/index.html',headers={'Cache-Control':'no-store'})
    servers=[]
    try:
        for port in (8010,5174):
            with socket.socket() as sock:
                try:
                    sock.bind(('127.0.0.1',port))
                except OSError:
                    raise SystemExit(f'Port {port} is busy. Stop your earlier CA360 window with Ctrl+C and retry.')
        for application,port in [(app,8010),(site,5174)]:
            srv=uvicorn.Server(uvicorn.Config(application,host='127.0.0.1',port=port,log_level='warning'))
            thread=Thread(target=srv.run,daemon=True)
            thread.start()
            servers.append((srv,thread))
        local=build_opener(ProxyHandler({}))
        for _ in range(200):
            if any(not t.is_alive() for _,t in servers):
                raise SystemExit('Startup failed. See the preceding error.')
            if all(s.started for s,_ in servers):
                with local.open(API+'/api/health',timeout=5) as r:
                    assert json.load(r)['status']=='ok'
                with local.open(LOOPBACK,timeout=5) as r:
                    assert r.status==200
                break
            time.sleep(.15)
        else:
            raise SystemExit('Startup timed out. Please retry.')
        print('[3/3] CA360 is ready at '+URL+'   Keep this window open. Press Ctrl+C to stop.',flush=True)
        if '--no-browser' not in sys.argv:
            webbrowser.open(URL)
        while all(t.is_alive() for _,t in servers):
            time.sleep(.5)
        raise SystemExit('A local server stopped.')
    except KeyboardInterrupt:
        print('Stopping CA360.')
    finally:
        for srv,_ in servers:
            srv.should_exit=True
        for _,t in servers:
            t.join(3)

if __name__=='__main__':
    if sys.version_info[:2] != (3,12):
        raise SystemExit("Please launch with Python 3.12.")
    if sys.prefix == sys.base_prefix:
        exe = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not exe.exists():
            print("Creating a private environment for CA360...",flush=True)
            subprocess.run([sys.executable, "-m", "venv", ".venv"], check=True)
        try:
            sys.exit(subprocess.call([str(exe), str(Path(__file__).resolve()), *sys.argv[1:]]))
        except KeyboardInterrupt:
            pass
    else:
        run()
