"""Authorized synthetic technical PDF through real private ledger, no network/paid API."""
import unittest,json,time
import test_drive_source as fixture
from test_history_bootstrap import CONFIG
from drive_intake import config,fingerprint
from drive_source import acquire
from scheduled_intake import tick,selection,schema,available_slots
class Scheduled(unittest.TestCase):
 def setUp(self):
  self.f=fixture.DriveSource('test_exact_authorized_source_without_rights_inference');self.f.setUp();f=self.f;self.p=f.p;self.db=f.db;self.profile='a'*64
  self.db.execute("INSERT INTO drive_processing(file_id,state,updated) VALUES (?, 'Pending content verification',0)",(f.ident,));self.db.execute('CREATE TABLE drive_owner_mapping(singleton INTEGER PRIMARY KEY,proof TEXT)');self.db.execute('INSERT INTO drive_owner_mapping VALUES(1,?)',(json.dumps({'format':'ueben-drive-owner-permission-map-1','config_sha':fingerprint(config(CONFIG)),'permission_ids':['123456789012'],'positive':2,'negative':1}),));self.db.commit()
 def tearDown(self):self.f.tearDown()
 def tick(self,allow=False):return tick(self.p,self.db,CONFIG,self.f.reader(),self.profile,allow_acquire=allow)
 def test_default_no_network_or_state_mutation(self):
  r=self.tick();self.assertEqual(r['planned'],1);self.assertEqual(self.f.calls,[]);self.assertIsNone(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='drive_acquisition_attempts'").fetchone())
 def test_exact_acquisition_once_and_rights_still_pending(self):
  r=self.tick(True);self.assertEqual(r['acquired'],1);self.assertEqual(self.tick(True)['acquired'],0);self.assertEqual(self.f.calls,['meta','media','meta']);j=self.p.db.execute('SELECT id FROM pipeline_jobs').fetchone()[0];self.assertEqual(self.p.stage(j,'rights')['state'],'pending');self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_rights').fetchone()[0],0)
 def test_queued_priority_reservations_bound_intake(self):
  self.p.register('b'*64,self.profile,published_refresh=True);self.p.register('c'*64,self.profile);self.assertEqual(available_slots(self.p),0);self.assertEqual(self.tick(True)['planned'],0);self.assertEqual(self.f.calls,[])
 def test_held_owner_never_downloaded(self):
  self.db.execute("UPDATE drive_candidates SET classification='hold: previously published exact file ID',active=0");self.db.commit();self.assertEqual(self.tick(True)['planned'],0);self.assertEqual(self.f.calls,[])
 def test_recover_committed_job_without_download(self):
  f=self.f;schema(self.db);self.db.execute("INSERT INTO drive_acquisition_attempts VALUES(?,?, 'started',?,NULL,NULL)",(f.ident,self.profile,time.time()));self.db.commit();job,_=acquire(self.p,self.db,CONFIG,f.reader(),f.ident,self.profile,authorized_source=True);calls=list(f.calls);r=self.tick(True);self.assertEqual(r['recovered'],1);self.assertEqual(f.calls,calls);self.assertEqual(self.db.execute('SELECT job_id FROM drive_acquisition_attempts').fetchone()[0],job)
 def test_ambiguous_interruption_holds_without_retry(self):
  f=self.f;schema(self.db);self.db.execute("INSERT INTO drive_acquisition_attempts VALUES(?,?, 'started',?,NULL,NULL)",(f.ident,self.profile,time.time()));self.db.commit();self.assertEqual(self.tick(True)['held'],1);self.assertEqual(self.tick(True)['planned'],0);self.assertEqual(f.calls,[])
 def test_proved_identity_required_even_in_plan(self):
  self.db.execute('DELETE FROM drive_owner_mapping');self.db.commit()
  with self.assertRaises(ValueError):self.tick()
  self.assertEqual(self.f.calls,[])
