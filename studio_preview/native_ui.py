"""Mount the English desk on the *existing* Runtime. Only GET presentation is adapted."""
from urllib.parse import urlsplit
from . import server as studio

def native_surface(base):
    class Native(base):
        def do_GET(self):
            p=urlsplit(self.path).path
            if p not in ('/studio','/panel') and p not in (set(studio.FILES)-{'/'}) and p not in {
                '/api/status','/api/activity','/api/setup','/api/history','/api/calibration',
                '/api/frame','/api/record','/api/receipt','/api/video'} and not (p=='/api/export' and urlsplit(self.path).query.startswith('id=')):
                return super().do_GET()
            if not self.trusted():return self.send(403,{'error':'origin_rejected'})
            self.runtime_read_port=self.server.server_port
            if p in ('/studio','/panel'):
                data=studio.FILES['/'].read_bytes().replace(b'<html lang="en">',b'<html lang="en" data-station="operator">')
                return self.reply(200,data,'text/html')
            return studio.Handler.do_GET(self)
        reply=studio.Handler.reply
    return Native
