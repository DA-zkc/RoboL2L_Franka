"""Serve one Studio shell on the installed Runtime. Mutation routes belong to the Runtime."""
from urllib.parse import urlsplit
from studio import server as studio

_CONTROLS = studio.ROOT / 'robol2l_deploy/web/studio-controls.html'
_READS = {'/api/status','/api/activity','/api/setup','/api/history','/api/calibration',
          '/api/frame','/api/record','/api/receipt','/api/video','/api/requests','/api/request','/api/initial-image','/api/playback'}

def native_surface(base,record_root=None):
    class Native(base):
        studio_record_root=record_root
        def do_GET(self):
            url = urlsplit(self.path)
            p = url.path
            if p in {'/', '/hardware', '/panel'}:
                if not self.trusted(): return self.send(403, {'error':'origin_rejected'})
                # Browsers retain the fragment. Studio translates old bookmarks in-place.
                self.send_response(302)
                self.send_header('Location', '/studio')
                self.send_header('Cache-Control','no-store')
                self.end_headers()
                return
            if p != '/studio' and not studio.static_file(p) and p not in _READS and not (p=='/api/export' and url.query.startswith('id=')):
                return super().do_GET()
            if not self.trusted():return self.send(403,{'error':'origin_rejected'})
            self.runtime_read_port=self.server.server_port
            if p=='/studio':
                page=studio.static_file('/').read_bytes().replace(b'<html lang="en">',b'<html lang="en" data-station="operator">')
                controls=(b'<div id="station-widgets" class="fr-list" hidden><p id="station-load-error" role="status"></p>'
                          +_CONTROLS.read_bytes()+b'</div>')
                return self.reply(200,page.replace(b'</main>',b'</main>'+controls),'text/html')
            return studio.Handler.do_GET(self)
        reply=studio.Handler.reply
    return Native
