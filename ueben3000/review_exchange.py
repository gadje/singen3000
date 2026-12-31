"""Authenticated review transport payloads (no network by default).

RSA public keys are static configuration; the private keys remain on their
respective authorized reviewer/worker. Handoff envelope is scoped to one
opaque review ID and direction. Keep exact encrypted bytes for idempotent
relay retries; decrypt and validate locally before acknowledging delivery.
"""
import base64
import json
import hashlib
import os
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pipeline import require,ishash

MAX=16*1024*1024
FMT="ueben-review-envelope-1"
def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def b64(data):return base64.b64encode(data).decode("ascii")
def unb64(value):return base64.b64decode(value,validate=True)
def aad(review_id,kind):
    require(ishash(review_id) and kind in ("evidence","correction"),"Invalid review envelope scope")
    return (FMT+":"+review_id+":"+kind).encode()
def oaep():
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None)
def encrypt(review_id,kind,payload,public_pem):
    context=aad(review_id,kind)
    pub=serialization.load_pem_public_key(public_pem)
    require(isinstance(pub,rsa.RSAPublicKey) and pub.key_size>=3072,"Invalid reviewer public key")
    plaintext=encode(payload)
    require(len(plaintext)<=MAX//2,"Review packet too large; isolate smaller passage")
    key=AESGCM.generate_key(bit_length=256);nonce=os.urandom(12)
    out=encode({"format":FMT,"id":review_id,"kind":kind,
        "wrapped_key":b64(pub.encrypt(key,oaep())),"nonce":b64(nonce),
        "ciphertext":b64(AESGCM(key).encrypt(nonce,plaintext,context))})
    require(len(out)<=MAX,"Encrypted packet too large")
    return out
def decrypt(review_id,kind,envelope,private_pem):
    context=aad(review_id,kind)
    require(isinstance(envelope,bytes) and 0<len(envelope)<=MAX,"Invalid packet size")
    e=json.loads(envelope)
    require(isinstance(e,dict) and set(e)=={"format","id","kind","wrapped_key","nonce","ciphertext"} and
            e["format"]==FMT and e["id"]==review_id and e["kind"]==kind,"Envelope scope differs")
    priv=serialization.load_pem_private_key(private_pem,password=None)
    require(isinstance(priv,rsa.RSAPrivateKey) and priv.key_size>=3072,"Invalid recipient key")
    key=priv.decrypt(unb64(e["wrapped_key"]),oaep())
    raw=AESGCM(key).decrypt(unb64(e["nonce"]),unb64(e["ciphertext"]),context)
    require(len(raw)<=MAX//2,"Oversized decrypted packet")
    return json.loads(raw)
def artifacts(p,hashes):
    return {h:b64(p.artifact(h).read_bytes()) for h in sorted(set(hashes))}
def evidence_packet(p,review_id):
    r=p.db.execute("SELECT * FROM review_outbox WHERE id=?",(review_id,)).fetchone()
    require(r is not None and r["status"] in ("pending","delivered"),"Review not open")
    e=json.loads(p.artifact(r["evidence_sha"]).read_text())
    return {"format":"ueben-review-evidence-packet-1","review_id":review_id,
            "evidence_sha":r["evidence_sha"],"input_sha":r["input_sha"],
            "artifacts":artifacts(p,[r["evidence_sha"]]+e["artifacts"])}
def check_artifacts(packet,expected):
    require(isinstance(packet,dict) and isinstance(packet.get("artifacts"),dict) and
            set(packet["artifacts"])==set(expected) and all(ishash(h) for h in expected),"Review artifact set differs")
    objects={}
    for h,v in packet["artifacts"].items():
        raw=unb64(v)
        require(hashlib.sha256(raw).hexdigest()==h,"Review artifact hash differs")
        objects[h]=raw
    return objects
def verify_evidence(review_id,packet):
    require(set(packet)=={"format","review_id","evidence_sha","input_sha","artifacts"} and
            packet["format"]=="ueben-review-evidence-packet-1" and packet["review_id"]==review_id and
            ishash(packet["evidence_sha"]) and ishash(packet["input_sha"]),"Invalid review packet")
    e=json.loads(unb64(packet["artifacts"][packet["evidence_sha"]]))
    require(e.get("format")=="ueben-review-evidence-1" and e.get("input_sha")==packet["input_sha"],
            "Evidence scope differs")
    obj=check_artifacts(packet,[packet["evidence_sha"]]+e["artifacts"])
    from pipeline import digest
    require(digest({"job":e["job"],"stage":e["stage"],"input":e["input_sha"],
                    "evidence":packet["evidence_sha"]})==review_id,"Review ID differs")
    return e,obj
def correction_packet(review_id,evidence_sha,input_sha,result):
    require(all(ishash(h) for h in (review_id,evidence_sha,input_sha)) and isinstance(result,bytes) and result,
            "Invalid correction scope")
    h=hashlib.sha256(result).hexdigest()
    manifest=encode({"format":"ueben-review-correction-1","issue_id":review_id,
                     "input_sha":input_sha,"evidence_sha":evidence_sha,"artifact_sha":h})
    mh=hashlib.sha256(manifest).hexdigest()
    return {"format":"ueben-review-correction-packet-1","review_id":review_id,"correction_sha":mh,
            "artifacts":{mh:b64(manifest),h:b64(result)}}
def apply_correction(p,review_id,packet):
    require(set(packet)=={"format","review_id","correction_sha","artifacts"} and
            packet["format"]=="ueben-review-correction-packet-1" and packet["review_id"]==review_id and
            ishash(packet["correction_sha"]),"Invalid correction packet")
    r=p.db.execute("SELECT * FROM review_outbox WHERE id=?",(review_id,)).fetchone()
    require(r is not None,"Unknown review")
    m=json.loads(unb64(packet["artifacts"][packet["correction_sha"]]))
    require(m.get("format")=="ueben-review-correction-1" and m.get("issue_id")==review_id and
            m.get("input_sha")==r["input_sha"] and m.get("evidence_sha")==r["evidence_sha"],"Stale correction")
    obj=check_artifacts(packet,[packet["correction_sha"],m["artifact_sha"]])
    for h,data in obj.items():require(p.put_artifact(data)==h,"Stored data differs")
    if r["status"]=="resolved":
        require(r["correction_sha"]==packet["correction_sha"],"Conflicting correction")
        return packet["correction_sha"]
    # Rights corrections need a separate independent permission attestation;
    # normal score corrections requeue the stage in the controller.
    if r["stage"]=="rights":
        from pipeline_intake import apply_rights_correction
        apply_rights_correction(p,review_id,packet["correction_sha"])
    else:p.resolve(review_id,packet["correction_sha"])
    return packet["correction_sha"]
