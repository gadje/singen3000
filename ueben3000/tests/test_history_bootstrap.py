import json,secrets,tempfile,unittest
from pathlib import Path
from cryptography.exceptions import InvalidTag
from history_bootstrap import keypair,seal,unseal,import_history,sha,encoded
from drive_intake import config,connect,bootstrapped_history
CONFIG=json.dumps({'format':'ueben-drive-config-1','folder_id':'synthetic-folder-123','owner_ids':['123456789012'],'ownership_filter_approved':True})
SEED={'archive':{'eligible_candidates':[]},'published_refresh':[]}
class Bootstrap(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.key,self.public=keypair(self.root/'keys');self.id=secrets.token_hex(32);self.raw=seal(self.id,SEED,CONFIG,self.public)
 def tearDown(self):self.temp.cleanup()
 def test_exact_import_and_lost_receipt(self):
  db=connect(self.root/'drive');bootstrapped_history(db,config(CONFIG),SEED);db.close() # crash after history committed before receipt
  one=import_history(self.root/'drive',self.id,self.raw,CONFIG,self.key.read_bytes());two=import_history(self.root/'drive',self.id,self.raw,CONFIG,self.key.read_bytes());self.assertEqual(one,two)
  self.assertEqual(one['envelope_sha'],sha(self.raw));self.assertEqual(one['seed_sha'],sha(encoded(SEED)))
  with self.assertRaises(ValueError):import_history(self.root/'drive',self.id,seal(self.id,SEED,CONFIG,self.public),CONFIG,self.key.read_bytes())
 def test_configuration_scope_and_ciphertext(self):
  other=json.dumps({**config(CONFIG),'folder_id':'another-fixture-123'})
  with self.assertRaises(ValueError):unseal(self.id,self.raw,other,self.key.read_bytes())
  with self.assertRaises(ValueError):unseal('f'*64,self.raw,CONFIG,self.key.read_bytes())
  e=json.loads(self.raw);e['ciphertext']=('A' if e['ciphertext'][0]!='A' else 'B')+e['ciphertext'][1:]
  with self.assertRaises(InvalidTag):unseal(self.id,encoded(e),CONFIG,self.key.read_bytes())
 def test_never_replace_existing_history(self):
  db=connect(self.root/'drive');old={'archive':{},'published_refresh':[{'technical':'existing'}]};bootstrapped_history(db,config(CONFIG),old);db.close()
  with self.assertRaises(ValueError):import_history(self.root/'drive',self.id,self.raw,CONFIG,self.key.read_bytes())
  db=connect(self.root/'drive');self.assertEqual(bootstrapped_history(db,config(CONFIG)),old);db.close()
if __name__=='__main__':unittest.main()
