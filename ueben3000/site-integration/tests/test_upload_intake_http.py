"""Actual local worker HTTP, D1/R2 and private pipeline ledger; no paid calls."""
import json,os,subprocess,tempfile,secrets,unittest,hashlib
from pathlib import Path
from unittest.mock import patch
from reportlab.pdfgen import canvas
from pipeline import Pipeline
from pipeline_intake import do_source
from upload_intake_client import UploadIntake,process,publication_key
ROOT=Path(__file__).parent
class UploadHTTP(unittest.TestCase):
 def test_exact_member_upload_to_ledger_and_lost_ack(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);file=root/'technical.pdf';c=canvas.Canvas(str(file));c.drawString(40,700,'Original synthetic technical upload fixture, no music');c.showPage();c.save();source=hashlib.sha256(file.read_bytes()).hexdigest()
   scope=secrets.token_hex(32);env={**os.environ,'UEBEN_TEST_UPLOAD_SCOPE':scope,'UEBEN_TEST_PDF':str(file)};proc=subprocess.Popen(['node',str(ROOT/'upload-intake-server.mjs')],env=env,stdout=subprocess.PIPE,text=True)
   try:
    line=proc.stdout.readline()
    while line and not line.startswith('UPLOAD_FIXTURE_READY:'):line=proc.stdout.readline()
    if not line:raise RuntimeError('Private synthetic upload server failed to start')
    origin=json.loads(line.split(':',1)[1])['origin'];reader=UploadIntake(origin,scope,local_test=True);p=Pipeline(root/'ledger')
    try:
     self.assertEqual(process(p,reader,'a'*64)['planned'],1);self.assertEqual(p.db.execute('SELECT COUNT(*) FROM pipeline_jobs').fetchone()[0],0)
     real=reader.ack
     def lost(row,job):real(row,job);raise RuntimeError('synthetic acknowledgement lost')
     with patch.object(reader,'ack',side_effect=lost):r=process(p,reader,'a'*64,allow_acquire=True)
     self.assertEqual(r['acquired'],1);self.assertEqual(r['ack_pending'],1);self.assertEqual(reader.list(),[])
     j=p.db.execute('SELECT id,source_sha FROM pipeline_jobs').fetchone();self.assertEqual(j['source_sha'],source);self.assertEqual(p.artifact(source).read_bytes(),file.read_bytes());self.assertEqual(p.stage(j['id'],'rights')['state'],'pending');self.assertEqual(p.db.execute('SELECT COUNT(*) FROM pipeline_rights').fetchone()[0],0)
     with patch.object(reader,'read',side_effect=AssertionError('Must not redownload exact source')):r=process(p,reader,'a'*64,allow_acquire=True)
     self.assertEqual(r['acknowledged'],1);self.assertEqual(r['ack_pending'],0);self.assertIsNotNone(publication_key(p,j['id'],source,'original-technical.pdf',origin+'/source-register'))
     do_source(p,p.claim(stages=['source']));self.assertEqual(p.stage(j['id'],'source')['state'],'done');self.assertEqual(p.stage(j['id'],'rights')['state'],'pending')
    finally:p.close()
   finally:proc.terminate();proc.wait(timeout=20);proc.stdout.close()
if __name__=='__main__':unittest.main()
