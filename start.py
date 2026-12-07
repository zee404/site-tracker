"""Bootstrap and run SiteOps locally without Docker (Python 3.10+)."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import threading
import venv
import webbrowser

ROOT = Path(__file__).resolve().parent


def data_directory():
    override = os.environ.get('SITEOPS_DATA_DIR')
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local'))) / 'SiteOps'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'SiteOps'
    return Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local' / 'share'))) / 'siteops'


def bootstrap():
    environment = ROOT / '.venv'
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not python.exists():
        print('Creating the local Python environment…', flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    requirements = ROOT / 'requirements-local.txt'
    signature = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = environment / '.siteops-requirements'
    if not marker.exists() or marker.read_text() != signature:
        print('Installing dependencies (internet required for first setup)…', flush=True)
        subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(requirements)], check=True)
        marker.write_text(signature)
    return subprocess.call([str(python), str(ROOT / 'start.py'), '--serve', *sys.argv[1:]])


def serve(args):
    from waitress import create_server
    os.chdir(ROOT)
    storage = data_directory()
    storage.mkdir(parents=True, exist_ok=True)
    # Local launch always uses the dedicated data directory, independent of Docker.
    os.environ['DATABASE'] = str(storage / 'portal.sqlite')
    from app import app
    try:
        server = create_server(app, host='127.0.0.1', port=args.port, threads=4,
                               max_request_body_size=80 * 1024 * 1024)
    except OSError as error:
        print(f'Cannot open port {args.port}: {error}\nClose the other instance or run python start.py --port 8090.', file=sys.stderr)
        return 1
    url = f'http://localhost:{args.port}'
    print(f'\nSiteOps is running at {url}\nDatabase: {storage / "portal.sqlite"}\nKeep this window open. Press Ctrl+C to stop.\n', flush=True)
    if not args.no_browser:
        timer = threading.Timer(1, lambda: webbrowser.open(url))
        timer.daemon = True
        timer.start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
    return 0


def main():
    if sys.version_info < (3, 10):
        print('Please install Python 3.10 or newer from python.org.', file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(description='Start the local SiteOps portal')
    parser.add_argument('--port', type=int, default=8089)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--serve', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('port must be between 1 and 65535')
    try:
        return serve(args) if args.serve else bootstrap()
    except KeyboardInterrupt:
        return 0
    except (OSError, subprocess.CalledProcessError) as error:
        print(f'Startup failed: {error}\nCheck your internet connection for initial setup, then run the launcher again.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
