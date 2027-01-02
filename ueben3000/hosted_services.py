"""Stable separately scoped hosted service credentials; no network on import.

Only actual independently locked cutover receipts authorize a real member scope.
Neither file ownership, test fixtures nor a secret alone authorizes publication.
The private review relay is independent of the public member backend.
"""
from dataclasses import dataclass,field
from types import MappingProxyType
from urllib.parse import urlsplit
from hmac import compare_digest
import json
from pipeline import require,ishash,digest
from cutover_guard import evaluate,origin
from review_recovery import fingerprint
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from stage_services import ORIGIN as PRIVATE_STAGE_ORIGIN

MEMBER_ROLES=('upload_intake','member_approval','member_readback','publish','revision','source_register')
def exact_https(value):
    out=origin(value,False)
    require(out==value,'Expected canonical exact HTTPS origin')
    return out

@dataclass(frozen=True,repr=False)
class HostedMemberScope:
    backend:str
    frontend:str
    deployment_sha:str
    plan_sha:str
    roles:object=field(repr=False)
    _verified:object=field(repr=False,default=None)
    def matches(self,role,secret):
        return self._verified is _VERIFIED and role in self.roles and isinstance(secret,str) and compare_digest(secret,self.roles[role])
    def token(self,role):
        require(self._verified is _VERIFIED and role in self.roles,'Unverified service scope')
        return self.roles[role]

_VERIFIED=object()
def parse_member_bundle(raw):
    require(isinstance(raw,str) and 0<len(raw)<16384,'Expected bounded member service bundle')
    v=json.loads(raw);require(isinstance(v,dict) and set(v)=={'format','backend_origin','frontend_origin','deployment_sha',*MEMBER_ROLES} and v['format']=='ueben-hosted-member-services-1','Unexpected stable member services fields')
    back,front=exact_https(v['backend_origin']),exact_https(v['frontend_origin'])
    require(back!=front and ishash(v['deployment_sha']) and v['deployment_sha']!='0'*64,'Invalid hosted deployment scope')
    require(all(ishash(v[r]) for r in MEMBER_ROLES) and len({v[r] for r in MEMBER_ROLES})==len(MEMBER_ROLES),'Dedicated distinct machine roles required')
    return v
def activate_member_scope(raw,plan,receipts,locked_receipt_shas,*,locked_plan_sha,locked_deployment_sha):
    """No effect; construction requires the actual independently locked receipt set."""
    v=parse_member_bundle(raw);readiness=evaluate(plan,receipts,locked_receipt_shas)
    require(readiness['production_ready'] and not readiness['simulation'] and readiness['executed_effects']==0 and plan['allow_publish'] is True and readiness['plan_sha']==locked_plan_sha,'Actual owner-approved publication cutover required')
    require(plan['frontend_origin'].rstrip('/')==v['frontend_origin'] and plan['backend_origin'].rstrip('/')==v['backend_origin'] and plan['publish_origin'].rstrip('/')==v['backend_origin'] and v['deployment_sha']==locked_deployment_sha,'Hosted service/locked plan scope differs')
    return HostedMemberScope(v['backend_origin'],v['frontend_origin'],v['deployment_sha'],locked_plan_sha,MappingProxyType({r:v[r] for r in MEMBER_ROLES}),_VERIFIED)
def verified_member(scope,origin_value,role,token):
    require(isinstance(scope,HostedMemberScope) and scope._verified is _VERIFIED and exact_https(origin_value)==scope.backend and scope.matches(role,token),'Exact authorized hosted role required')
    return scope

@dataclass(frozen=True,repr=False)
class PrivateRecoveryScope:
    origin:str
    deployment_sha:str
    owner_public_pem:bytes
    owner_sha:str
    service_token:str=field(repr=False)
    platform_token:str=field(repr=False)
    _verified:object=field(repr=False,default=None)
def activate_private_recovery_scope(*,binding,locked_binding_sha,owner_public_pem,service_token,platform_token):
    """Bind the owner-private stage service to its independently verified
    real owner public key and exact deployment. Key-loss offers still require
    a valid owner-signed per-review authorization.
    """
    require(isinstance(binding,dict) and set(binding)=={'format','origin','deployment_sha','owner_sha','evidence_sha','passed','kind'} and binding['format']=='ueben-private-recovery-binding-1' and binding['kind']=='verified' and binding['passed'] is True and digest(binding)==locked_binding_sha,'Verified private recovery binding required')
    require(exact_https(binding['origin'])==PRIVATE_STAGE_ORIGIN and all(ishash(binding[k]) for k in ('deployment_sha','owner_sha','evidence_sha')) and ishash(service_token),'Wrong private recovery deployment or role')
    require(isinstance(platform_token,str) and 0<len(platform_token)<4096 and not any(x.isspace() for x in platform_token),'Missing private Site service access')
    require(isinstance(owner_public_pem,bytes),'Expected public PEM only')
    key=serialization.load_pem_public_key(owner_public_pem);require(isinstance(key,ed25519.Ed25519PublicKey) and fingerprint(key)==binding['owner_sha'],'Owner public fingerprint differs')
    return PrivateRecoveryScope(binding['origin'],binding['deployment_sha'],owner_public_pem,binding['owner_sha'],service_token,platform_token,_VERIFIED)
def verified_recovery(scope,origin_value,token):
    require(isinstance(scope,PrivateRecoveryScope) and scope._verified is _VERIFIED and exact_https(origin_value)==scope.origin and isinstance(token,str) and compare_digest(scope.service_token,token),'Exact verified private recovery role required')
    return scope
