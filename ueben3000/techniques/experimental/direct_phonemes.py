"""Strict reviewed direct-phoneme route, model-neutral, isolated prototype."""
from dataclasses import dataclass
import re, hashlib, json
@dataclass(frozen=True)
class PhoneEvent:
    source_sha256:str; event_id:str; start_frame:int; end_frame:int; technique:str; phones:tuple[str,...]
    def __post_init__(self):
        if not isinstance(self.source_sha256,str) or not re.fullmatch('[a-f0-9]{64}',self.source_sha256):raise ValueError('Bad source SHA')
        if not isinstance(self.event_id,str) or not self.event_id.strip() or len(self.event_id)>256 or type(self.start_frame)!=int or type(self.end_frame)!=int or not 0<=self.start_frame<self.end_frame:raise ValueError('Bad event interval')
        if self.technique not in ('speech_whisper','speech_shout'):raise ValueError('Unsupported reviewed technique')
        if not isinstance(self.phones,tuple) or not self.phones or len(self.phones)>256 or any(not isinstance(p,str) or not p or len(p)>16 or any(c.isspace() or ord(c)<32 for c in p) or '<' in p or '>' in p for p in self.phones):raise ValueError('Explicit phoneme tokens only; no style injection')

def encode_event(event,inventory,*,inventory_sha256):
    """Authoritative locked model inventory: exact tokens, no G2P fallback, no ignored characters."""
    if not isinstance(inventory,dict) or not inventory or any(not isinstance(k,str) or not k or type(v) is not int or v<0 for k,v in inventory.items()) or len(set(inventory.values()))!=len(inventory):raise ValueError('Invalid token inventory')
    got=hashlib.sha256(json.dumps(inventory,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if got!=inventory_sha256:raise ValueError('Inventory lock mismatch')
    missing=sorted(set(event.phones)-inventory.keys())
    if missing:raise ValueError('Unsupported explicit phonemes: '+repr(missing))
    return [inventory[p] for p in event.phones]
