import hashlib,tempfile,unittest
from pathlib import Path
from stage_context import FILES,ROOT,build
class Context(unittest.TestCase):
 def test_only_exact_allowlisted_code(self):
  with tempfile.TemporaryDirectory() as d:
   dest=Path(d)/'context';r=build(dest)
   names={str(p.relative_to(dest)) for p in dest.rglob('*') if p.is_file()}
   self.assertEqual(names,{'Dockerfile',*{'code/'+n for n in FILES}})
   for n in FILES:self.assertEqual(hashlib.sha256((dest/'code'/n).read_bytes()).hexdigest(),r[n])
   with self.assertRaises(ValueError):build(dest)
if __name__=='__main__':unittest.main()
