import os,secrets,tempfile
from pathlib import Path
from history_bootstrap import BootstrapRelay,keypair,seal,import_history
from test_history_bootstrap import CONFIG,SEED
origin=os.environ['UEBEN_TEST_HISTORY_RELAY'];dot=BootstrapRelay(origin,os.environ['UEBEN_TEST_HISTORY_DOT'],local=True);worker=BootstrapRelay(origin,os.environ['UEBEN_TEST_HISTORY_WORKER'],local=True)
with tempfile.TemporaryDirectory() as d:
 root=Path(d);key,public=keypair(root/'keys');ident=secrets.token_hex(32);raw=seal(ident,SEED,CONFIG,public)
 assert dot.offer(ident,raw)['state']=='offered';assert dot.offer(ident,raw)['state']=='offered'
 proof=import_history(root/'drive',ident,worker.call('fetch',ident),CONFIG,key.read_bytes()) # interrupted after local commit
 assert worker.receive(root/'drive',ident,CONFIG,key.read_bytes())==proof
 assert worker.receive(root/'drive',ident,CONFIG,key.read_bytes())==proof
 assert dot.call('status',ident)['state']=='consumed'
print('Private bootstrap receipt recovered without reseeding')
