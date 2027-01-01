import os,secrets,tempfile
from pathlib import Path
from history_bootstrap import BootstrapRelay,keypair,seal,import_history,receive_pending
from test_history_bootstrap import CONFIG,SEED
origin=os.environ['UEBEN_TEST_HISTORY_RELAY'];dot=BootstrapRelay(origin,os.environ['UEBEN_TEST_HISTORY_DOT'],local=True);worker=BootstrapRelay(origin,os.environ['UEBEN_TEST_HISTORY_WORKER'],local=True)
with tempfile.TemporaryDirectory() as d:
 root=Path(d);key,public=keypair(root/'keys');ident=secrets.token_hex(32);raw=seal(ident,SEED,CONFIG,public)
 assert dot.offer(ident,raw)['state']=='offered';assert dot.offer(ident,raw)['state']=='offered'
 proof=import_history(root/'drive',ident,worker.call('fetch',ident),CONFIG,key.read_bytes()) # interrupted after local commit
 assert worker.receive(root/'drive',ident,CONFIG,key.read_bytes())==proof
 assert worker.receive(root/'drive',ident,CONFIG,key.read_bytes())==proof
 assert dot.call('status',ident)['state']=='consumed'
 assert receive_pending(root/'drive',worker,CONFIG,key.read_bytes())==proof
 # A fresh worker can discover the one unconsumed offer without a new secret.
 ident2=secrets.token_hex(32);raw2=seal(ident2,SEED,CONFIG,public);dot.offer(ident2,raw2)
 assert receive_pending(root/'other-drive',worker,CONFIG,key.read_bytes())['id']==ident2
 assert not worker.pending()
print('Private bootstrap receipt recovered without reseeding')
