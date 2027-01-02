import json,re,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from drive_preview import parse,inventory,classify
FOLDER='rootfolder00001';OTHER='subfolder00001';OWN={'123456789012345','222222222222222'}
def row(i,name,mime,folder,owners):
 r=[None]*15;r[:4]=[i,[folder],name,mime];r[14]=[[1,owners[0],None,None,None,None,0,None,None,None,owners[1]]] if owners else None
 return r
def page(rows):
 data=json.dumps([rows],ensure_ascii=True).replace("'",r"\x27")
 return "_DRIVE_ivd'] = '"+data+"';"
class Preview(unittest.TestCase):
 def test_inventory_and_attribution(self):
  p={FOLDER:page([row(OTHER,'folder','application/vnd.google-apps.folder',FOLDER,list(OWN)),row('scorefile00001','A.pdf','application/pdf',FOLDER,list(OWN)),row('scorefile00002','B.pdf','application/pdf',FOLDER,['333333333333333','444444444444444'])]),OTHER:page([row('scorefile00003','C.pdf','application/pdf',OTHER,[])])}
  rows,count=inventory(FOLDER,p.__getitem__);self.assertEqual(count,2);self.assertEqual(len(rows),4)
  history={'archive':{'eligible_candidates':[{'file_id':'scorefile00001'}]}}
  out=classify(rows,OWN,history,True);states={r['filename']:r['status'] for r in out};self.assertTrue(states['A.pdf'].startswith('provisional'));self.assertTrue(states['B.pdf'].startswith('excluded'));self.assertTrue(states['C.pdf'].startswith('excluded'))
  self.assertEqual(next(r['addition_proof'] for r in out if r['filename']=='A.pdf'),'unavailable (ownership metadata only)')
 def test_publication_duplicate_hold(self):
  rows=parse(page([row('scorefile00001','A.pdf','application/pdf',FOLDER,list(OWN))]),FOLDER)
  out=classify(rows,OWN,{'published_refresh':[{'source_drive_id':'scorefile00001'}]},True)
  self.assertTrue(out[0]['status'].startswith('hold'))
 def test_new_owned_candidate_and_duplicate_titles(self):
  rows=parse(page([row('scorefile00001','New score.pdf','application/pdf',FOLDER,list(OWN)),row('scorefile00002','Old score.pdf','application/pdf',FOLDER,list(OWN))]),FOLDER)
  hist={'archive':{'eligible_candidates':[{'file_id':'oldscore00001','filename':'Old score.pdf'}]}}
  result={r['filename']:r['status'] for r in classify(rows,OWN,hist,True)}
  self.assertTrue(result['New score.pdf'].startswith('provisional'))
  self.assertTrue(result['Old score.pdf'].startswith('hold'))
  review={r['filename']:r['status'] for r in classify(rows,OWN,hist,False)}
  self.assertTrue(review['New score.pdf'].startswith('review'))
 def test_unknown_and_malformed_fail(self):
  with self.assertRaises(ValueError):parse('not metadata',FOLDER)
  with self.assertRaises(ValueError):parse(page([row('scorefile00001','A.pdf','application/pdf',OTHER,list(OWN))]),FOLDER)
if __name__=='__main__':unittest.main()
