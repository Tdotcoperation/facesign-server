import logging
from logging.handlers import RotatingFileHandler
import os
import threading
import time
import webbrowser
import uvicorn
from facesign.runtime import InstanceLock, reserve_port
from facesign.storage import DATA


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    with InstanceLock(DATA / 'server.lock'):
        from server import app, configured
        handler = RotatingFileHandler(DATA / 'server.log', maxBytes=1_000_000, backupCount=3, encoding='utf-8')
        host = os.environ.get('FACESIGN_BIND', '127.0.0.1')
        cert, key = os.environ.get('FACESIGN_TLS_CERT'), os.environ.get('FACESIGN_TLS_KEY')
        if host != '127.0.0.1' and not (cert and key and os.environ.get('FACESIGN_HOSTS')):
            raise RuntimeError('외부 연결에는 TLS 인증서, 키 및 FACESIGN_HOSTS 설정이 필요합니다.')
        sock, saved, port = reserve_port(DATA / 'server.json', host)
        scheme = 'https' if cert and key else 'http'
        public_host = os.environ.get('FACESIGN_HOSTS', '127.0.0.1').split(',')[0] if cert else '127.0.0.1'
        url = f'{scheme}://{public_host}:{port}/consolemanager'
        print(f'Polaris Facesign: {url}')
        if port != saved:
            print(f'포트 충돌로 {saved}에서 {port}로 변경되었습니다.')
        server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level='info', access_log=False, proxy_headers=False, ssl_certfile=cert, ssl_keyfile=key, ws_max_size=3_000_000, ws_max_queue=2, limit_concurrency=50, timeout_keep_alive=5))
        logging.getLogger('uvicorn.error').addHandler(handler)
        icon = None
        if os.name == 'nt' and not os.environ.get('FACESIGN_NO_TRAY'):
            try:
                import pystray
                from PIL import Image, ImageDraw
                picture = Image.new('RGB', (64, 64), '#14233a')
                ImageDraw.Draw(picture).ellipse((12,12,52,52), outline='#408bff', width=5)
                def stop(icon, item):
                    server.should_exit = True
                icon = pystray.Icon('Facesign', picture, 'Polaris Facesign · 알파', pystray.Menu(pystray.MenuItem('관리자 콘솔 열기', lambda icon,item: webbrowser.open(url)), pystray.MenuItem('서버 종료하기', stop)))
                icon.run_detached()
                if port != saved:
                    icon.notify(f'서버 포트가 {saved}에서 {port}로 변경되었습니다.', 'Polaris Facesign')
            except Exception:
                logging.getLogger('uvicorn.error').warning('시스템 트레이를 시작하지 못했습니다. 콘솔에서 종료해 주세요.')
        marker = DATA / 'running.json'
        if marker.exists():
            logging.getLogger('uvicorn.error').warning('이전 실행이 정상적으로 종료되지 않았습니다. 데이터베이스 복구 검사를 수행합니다.')
            from facesign.storage import db
            with db() as c:
                if c.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise RuntimeError('데이터베이스 검사가 실패했습니다. 백업 복구가 필요합니다.')
        marker.write_text('{"running":true}', encoding='utf-8')
        first_run = not configured() and not os.environ.get('FACESIGN_NO_BROWSER')
        def open_when_ready():
            for _ in range(100):
                if server.started:
                    if first_run:
                        webbrowser.open(url)
                    return
                if server.should_exit:
                    return
                time.sleep(0.1)
        threading.Thread(target=open_when_ready, daemon=True).start()
        try:
            server.run(sockets=[sock])
            marker.unlink(missing_ok=True)
        finally:
            sock.close()
            if icon:
                icon.stop()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(str(exc))
        raise SystemExit(1)
