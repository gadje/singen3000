import unittest,json,hashlib
from direct_phonemes import PhoneEvent,encode_event
# Original synthetic token inventory for dependency-free contract tests.
I={x:i for i,x in enumerate(('k','ʁ','ɑ','ʃ','a','t','<pad>','<burst>','<hushed_whisper>',' '))}; LOCK=hashlib.sha256(json.dumps(I,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
class TestDirectPhones(unittest.TestCase):
 def event(self,**kwargs):
  d=dict(source_sha256='0'*64,event_id='e1',start_frame=0,end_frame=12,technique='speech_whisper',phones=('k','ʁ','ɑ','ʃ'));d.update(kwargs); return PhoneEvent(**d)
 def test_exact(self):self.assertEqual(encode_event(self.event(),I,inventory_sha256=LOCK),[I[p] for p in ('k','ʁ','ɑ','ʃ')])
 def test_unsupported(self):
  for p in ('ǀ','ǃ','ǂ','ǁ','ʙ','ʀ','ɬ','ɮ','ɸ'):
   with self.subTest(p=p), self.assertRaisesRegex(ValueError,'Unsupported'):encode_event(self.event(phones=('a',p,'t')),I,inventory_sha256=LOCK)
 def test_no_style_or_space_injection(self):
  for p in ('<hushed_whisper>','<burst>','<pad>',' ','\t','a b'):
   with self.assertRaises(ValueError):self.event(phones=(p,))
 def test_hash(self):
  with self.assertRaisesRegex(ValueError,'lock mismatch'):encode_event(self.event(),I,inventory_sha256='0'*64)
 def test_invalid_inventory(self):
  for inventory in ({'a':True},{'a':-1},{'a':1,'b':1}):
   with self.assertRaisesRegex(ValueError,'Invalid token inventory'):encode_event(self.event(),inventory,inventory_sha256=LOCK)
 def test_source_geometry(self):
  for kw in ({'source_sha256':'invalid'},{'start_frame':12},{'technique':'sing'},{'phones':()},{'phones':['a']}):
   with self.assertRaises(ValueError):self.event(**kw)
if __name__=='__main__':unittest.main()
