"""Start the two installed local inference services, without inheriting model keys."""
import os
from pathlib import Path
import socket
import subprocess
import sys
from urllib.parse import urlparse
from robol2l_deploy.providers.perception import configuration


def ensure_local_services():
    config=configuration()
    if not config.get('enabled'):return
    root=Path(__file__).resolve().parents[2]
    folder=root/'.robol2l/perception';folder.mkdir(parents=True,exist_ok=True)
    for service,key in (('sam3','sam3_url'),('contact_graspnet','graspnet_url')):
        url=urlparse(config.get(key,''))
        if url.hostname!='127.0.0.1' or not url.port:continue
        try:
            with socket.create_connection((url.hostname,url.port),timeout=.3):continue
        except OSError:pass
        env={key:value for key,value in os.environ.items() if key in ('PATH','HOME','LANG','LD_LIBRARY_PATH','CUDA_VISIBLE_DEVICES')}
        with (folder/(service+'.log')).open('ab') as log:
            subprocess.Popen([sys.executable,str(root/'scripts/perception-service.py'),service],cwd=root,
                env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
