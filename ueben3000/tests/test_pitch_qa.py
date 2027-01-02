"""Pure synthetic signal checks; no musical source or model assets."""
import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_job import check_voiced_runs

SR=44100; HOP=512

def tone(freq,frames):
    return .1*np.sin(2*np.pi*freq*np.arange(frames*HOP)/SR)

class PitchQA(unittest.TestCase):
    def test_sustained_correct(self): self.assertEqual(check_voiced_runs(tone(220,86),[[86,220]],SR,HOP,'T'),(1,0))
    def test_dropout_in_second_half(self):
        y=tone(220,86);y[len(y)//2:]=0
        with self.assertRaisesRegex(ValueError,'silent sustained'):check_voiced_runs(y,[[86,220]],SR,HOP,'T')
    def test_mistuned_note(self):
        with self.assertRaisesRegex(ValueError,'pitch/periodicity'):check_voiced_runs(tone(250,86),[[86,220]],SR,HOP,'T')
    def test_short_note_requires_manual_review(self):self.assertEqual(check_voiced_runs(tone(220,10),[[10,220]],SR,HOP,'T'),(0,1))

if __name__=='__main__':unittest.main()
