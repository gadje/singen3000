"""Synthetic byte-only tests for private review envelope and tamper rejection."""
import tempfile
import unittest
from pathlib import Path
import sys
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.exceptions import InvalidTag
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from real_score_review import seal,unseal

class ReviewEnvelope(unittest.TestCase):
    def test_roundtrip_tamper_no_overwrite(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
            (p/'priv').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
            (p/'pub').write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
            (p/'raw').write_bytes(b'original synthetic byte fixture'*17)
            seal(p/'raw',p/'pub',p/'sealed');self.assertNotIn((p/'raw').read_bytes(),(p/'sealed').read_bytes())
            unseal(p/'sealed',p/'priv',p/'out');self.assertEqual((p/'raw').read_bytes(),(p/'out').read_bytes())
            with self.assertRaises(FileExistsError):unseal(p/'sealed',p/'priv',p/'out')
            data=bytearray((p/'sealed').read_bytes());data[-1]^=1;(p/'tampered').write_bytes(data)
            with self.assertRaises(InvalidTag):unseal(p/'tampered',p/'priv',p/'bad')
            self.assertFalse((p/'bad').exists())
