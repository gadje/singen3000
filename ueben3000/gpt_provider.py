"""Opt-in OpenAI Responses provider for GPT notation routing.

No network request is made at construction or import. The caller must pass a
confirmed budget and consent to send the authorised image crop to the API.
Keep this provider separate from the network-denied DiffSinger synthesis worker.
"""
import base64
from decimal import Decimal
import json
import os
import re
import urllib.error
import urllib.request
from gpt_notation import SOL, ASTRA, validate_spec, sha

# Standard short-context USD per million tokens, checked 2026-12-26.
RATES = {SOL:(Decimal(2),Decimal(10)), ASTRA:(Decimal(8),Decimal(40))}
BASE = "https://api.openai.com/v1/responses"
MILLION = Decimal(1_000_000)

# Only known, non-sensitive API error identifiers are permitted in logs.
SAFE_ERROR_CODES = frozenset({
    "rate_limit_exceeded", "slow_down", "flex_unavailable", "billing_not_active",
    "credit_balance_exhausted", "api_key_spend_limit_exceeded",
    "project_spend_limit_exceeded", "organization_spend_limit_exceeded",
    "organization_usage_limit_exceeded", "insufficient_quota",
    "billing_hard_limit_reached", "invalid_api_key", "model_not_found",
    "invalid_request_error", "unsupported_value", "invalid_value",
    "missing_required_parameter", "permission_denied",
})

def safe_error_label(raw):
    try:
        body=json.loads(raw)
        error=body.get("error",{})
        code=error.get("code")
        kind=error.get("type")
        if isinstance(code,str) and code in SAFE_ERROR_CODES:
            return "code="+code
        if isinstance(kind,str) and kind in SAFE_ERROR_CODES:
            return "type="+kind
    except (ValueError,TypeError,AttributeError):
        pass
    return "code=unknown"

class ProviderError(RuntimeError):
    pass

class ProviderBudgetStop(ProviderError):
    """No generation submitted for this pass; durable budget exhausted."""

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class OpenAIProvider:
    def __init__(self, *, allow_remote, budget_usd, max_calls, max_output_tokens=8192,
                 max_input_tokens=60_000, request=None):
        if allow_remote is not True:
            raise ProviderError("Remote transcription must be explicitly enabled")
        self.limit=Decimal(str(budget_usd))
        if not self.limit.is_finite() or not 0<self.limit<=100:
            raise ProviderError("Provide a positive bounded per-run USD budget")
        if type(max_calls) is not int or not 1<=max_calls<=400:
            raise ProviderError("Invalid maximum request count")
        if type(max_output_tokens) is not int or not 1024<=max_output_tokens<=32768:
            raise ProviderError("Invalid output token cap")
        if type(max_input_tokens) is not int or not 1<=max_input_tokens<=128000:
            raise ProviderError("Invalid input token cap")
        self.max_calls=max_calls
        self.max_output_tokens=max_output_tokens
        self.max_input_tokens=max_input_tokens
        self.calls=0
        self.reserved=Decimal(0)
        self.usage=[]
        self._request=request if request is not None else self._http
        self._journal=None
        self._pipeline=None
        self._pass_id=None

    def bind_pipeline(self,ledger,claim):
        # Production adapters must bind the trusted local private ledger and
        # an exact fenced stage; existing offline/one-shot benchmarks retain
        # their separate bounded journal.
        if self.calls or self._pipeline is not None:
            raise ProviderError("Cannot replace an active pipeline budget")
        if claim.get("stage") not in {"layout","transcribe","verify"}:
            raise ProviderError("Not a paid transcription stage")
        self._pipeline=(ledger,claim["job"],claim["stage"],claim["token"])

    def begin_pass(self,pass_id):
        # Stable semantic pass identity, not an ephemeral retry UUID. The
        # controller also hashes source, crop, prompt, schema and model.
        if self._pipeline is None or self._pass_id is not None or not isinstance(pass_id,str) or not re.fullmatch(r"[a-zA-Z0-9:_-]{1,120}",pass_id):
            raise ProviderError("Set one stable independent pass identity")
        self._pass_id=pass_id

    def start_journal(self,path):
        from gpt_checkpoint import make_directory,write_event
        if self.calls or self._journal is not None:
            raise ProviderError("Cannot reset an existing request budget journal")
        self._journal=make_directory(path)
        write_event(self._journal,"0000-budget.json",{"format":"ueben-api-journal-1","budget_usd":str(self.limit),"maximum_calls":self.max_calls,"max_output_tokens":self.max_output_tokens})

    def _record(self,kind,value):
        if self._journal is not None:
            from gpt_checkpoint import write_event
            write_event(self._journal,f"{self.calls:04d}-{kind}.json",value)


    @staticmethod
    def _http(path,body):
        key=os.environ.get("OPENAI_API_KEY","")
        if not key or any(c.isspace() for c in key):
            raise ProviderError("Set OPENAI_API_KEY through the private runtime secret store")
        if path not in ("","/input_tokens"):
            raise ProviderError("Unexpected API endpoint")
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        try:
            request=urllib.request.Request(BASE+path,data=json.dumps(body).encode(),method="POST",
                headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json"})
            with opener.open(request,timeout=240) as r:
                if r.geturl()!=BASE+path:
                    raise ProviderError("Unexpected API redirect")
                raw=r.read(8*1024*1024+1)
            if len(raw)>8*1024*1024:
                raise ProviderError("API response too large")
            return json.loads(raw)
        except urllib.error.HTTPError as e:
            # Keep only allowlisted identifiers; never log API response bodies,
            # request content, account identifiers or credentials.
            try:
                label=safe_error_label(e.read(65536))
            except OSError:
                label="code=unknown"
            raise ProviderError(f"OpenAI API HTTP {e.code} ({label}); no automatic retry") from None
        except (urllib.error.URLError,TimeoutError,OSError,ValueError):
            raise ProviderError("OpenAI API transport or response failure; no automatic retry") from None

    def __call__(self, model,prompt,spec,crop,schema):
        validate_spec(spec)
        return self._image_response(model,prompt,spec,crop,schema,"ueben_notation_chunk")

    def layout(self,model,prompt,spec,crop,schema):
        # A distinct, validated scope for full-page layout discovery.
        from gpt_layout import validate_page_spec
        validate_page_spec(spec)
        return self._image_response(model,prompt,spec,crop,schema,"ueben_layout_page")

    def _image_response(self,model,prompt,spec,crop,schema,format_name):
        if not isinstance(crop,bytes) or not 0<len(crop)<=8*1024*1024 or sha(crop)!=spec["crop_sha256"]:
            raise ProviderError("Source crop integrity check failed")
        if crop.startswith(b"\x89PNG\r\n\x1a\n"): typ="png"
        elif crop.startswith(b"\xff\xd8\xff"): typ="jpeg"
        else: raise ProviderError("Remote input must be an original PNG/JPEG crop")
        if model not in RATES:
            raise ProviderError("Unapproved model")
        if self.calls>=self.max_calls:
            raise ProviderBudgetStop("API call budget exceeded")
        if self.reserved>=self.limit:
            raise ProviderBudgetStop("API budget exhausted")
        rate_in,rate_out=RATES[model]
        common={
            "model":model,
            "reasoning":{"effort":"medium" if model==SOL else "high"},
            "input":[
                {"role":"developer","content":[{"type":"input_text","text":prompt}]},
                {"role":"user","content":[
                    {"type":"input_text","text":"Inspect this exact source scope: "+json.dumps(spec,sort_keys=True)},
                    {"type":"input_image","image_url":"data:image/"+typ+";base64,"+base64.b64encode(crop).decode(),"detail":"high"},
                ]},
            ],
            "text":{"format":{"type":"json_schema","name":format_name,"schema":schema,"strict":True}},
        }
        request_key=None
        if self._pipeline is not None:
            from pipeline import digest
            if self._journal is None or self._pass_id is None:
                raise ProviderError("Production calls require a durable journal and independent pass identity")
            request_key=digest({"scope":spec,"prompt":prompt,"schema":schema,"format":format_name,
                               "model":model,"pass":self._pass_id,"cap":self.max_output_tokens,
                               "reasoning":common["reasoning"]})
            self._pass_id=None
            ledger,job,stage,token=self._pipeline
            try:
                ledger.api_preflight(job,stage,token,request_key,spec.get("source_sha256"))
            except ValueError as exc:
                raise ProviderError("Pipeline preflight blocked paid request") from exc
        # The count endpoint receives the same private input as generation.
        counted=self._request("/input_tokens",common)
        n=counted.get("input_tokens") if isinstance(counted,dict) else None
        if type(n) is not int or not 0<n<=self.max_input_tokens:
            raise ProviderError("API count missing or exceeds input limit")
        worst=(Decimal(n)*rate_in+Decimal(self.max_output_tokens)*rate_out)/MILLION
        if self.reserved+worst>self.limit:
            raise ProviderBudgetStop("Next request exceeds remaining estimated USD budget")
        if request_key is not None:
            from pipeline import BudgetInsufficient
            try:
                ledger.reserve_api(job,stage,token,request_key,int(worst*MILLION))
            except BudgetInsufficient as exc:
                raise ProviderBudgetStop("Application budget blocked generation") from exc
            except ValueError as exc:
                raise ProviderError("Pipeline budget blocked paid request") from exc
        # Reserve worst-case cost BEFORE submitting; retain it if outcome unclear.
        self.reserved+=worst
        self.calls+=1
        self._record("reserved",{"model":model,"source_sha256":spec.get("source_sha256"),"crop_sha256":spec["crop_sha256"],"request_worst_case_usd":str(worst),"total_reserved_usd":str(self.reserved)})
        response=self._request("",{**common,"max_output_tokens":self.max_output_tokens,
                                      "store":False,"service_tier":"default"})
        raw_sha=None
        if request_key is not None:
            # Persist the raw response and link it to the reservation before
            # parsing or settling usage. An incomplete response is retained.
            try:
                raw_sha=ledger.put_artifact(json.dumps(response,sort_keys=True,separators=(",",":")).encode())
                ledger.record_api_response(request_key,raw_sha)
            except (TypeError,ValueError,OSError) as exc:
                raise ProviderError("Failed to retain private response; no automatic retry") from exc
        if not isinstance(response,dict):
            raise ProviderError("Invalid API response")
        usage=response.get("usage")
        if not isinstance(usage,dict):
            raise ProviderError("Response lacks token usage; reserved cost retained")
        actual_in=usage.get("input_tokens"); actual_out=usage.get("output_tokens")
        if type(actual_in) is not int or type(actual_out) is not int or not 0<=actual_in<=n or not 0<=actual_out<=self.max_output_tokens:
            raise ProviderError("Unexpected API token use; stop and inspect billing")
        actual=(Decimal(actual_in)*rate_in+Decimal(actual_out)*rate_out)/MILLION
        if request_key is not None:
            try:ledger.settle_api(request_key,int(actual*MILLION),raw_sha)
            except ValueError as exc:
                raise ProviderError("Failed to reconcile pipeline usage; no automatic retry") from exc
        self.reserved+=actual-worst
        self.usage.append({"model":model,"input_tokens":actual_in,"output_tokens":actual_out,"estimated_usd":str(actual)})
        self._record("usage",{**self.usage[-1],"total_estimated_or_reserved_usd":str(self.reserved)})

        return self.parse_completed(response)

    def recover_pass(self,model,prompt,spec,crop,schema,pass_id,*,layout=False):
        """Recover exactly one settled response without a remote request.

        No result means no reservation existed; an ambiguous or incomplete
        reservation is deliberately not replayed. A new stage lease is needed.
        """
        from pipeline import digest
        if self._pipeline is None or self._pass_id is not None or not isinstance(pass_id,str) or not re.fullmatch(r"[a-zA-Z0-9:_-]{1,120}",pass_id):
            raise ProviderError("Recovery requires a bound stage and stable pass identity")
        if layout:
            from gpt_layout import validate_page_spec
            validate_page_spec(spec)
        else:
            validate_spec(spec)
        if not isinstance(crop,bytes) or not 0<len(crop)<=8*1024*1024 or sha(crop)!=spec["crop_sha256"] or model not in RATES:
            raise ProviderError("Recovered crop or model differs")
        ledger,job,stage,token=self._pipeline
        ledger.owned(job,stage,token)
        fmt="ueben_layout_page" if layout else "ueben_notation_chunk"
        k=digest({"scope":spec,"prompt":prompt,"schema":schema,"format":fmt,
                  "model":model,"pass":pass_id,"cap":self.max_output_tokens,
                  "reasoning":{"effort":"medium" if model==SOL else "high"}})
        row=ledger.db.execute("SELECT * FROM api_reservation WHERE request_key=?",(k,)).fetchone()
        if row is None:return None
        if row["job"]!=job or row["stage"]!=stage or row["source_sha"]!=spec["source_sha256"] or row["actual_micros"] is None or not row["response_sha"]:
            raise ProviderError("Prior request needs reconciliation; no automatic replay")
        try:
            raw=json.loads(ledger.artifact(row["response_sha"]).read_text())
        except (ValueError,OSError) as exc:
            raise ProviderError("Recovered response missing or modified; no replay") from exc
        return self.parse_completed(raw)

    @staticmethod
    def parse_completed(response):
        if not isinstance(response,dict):
            raise ProviderError("Invalid API response")
        if response.get("status")!="completed":
            raise ProviderError("Incomplete or failed model response")
        output=response.get("output",[])
        if not isinstance(output,list):
            raise ProviderError("Invalid response output")
        items=[]
        for item in output:
            if not isinstance(item,dict):
                raise ProviderError("Invalid response message")
            if item.get("type")=="message":
                items.extend(item.get("content",[]))
        if len(items)!=1 or not isinstance(items[0],dict) or items[0].get("type")!="output_text":
            raise ProviderError("Model returned a refusal or unsupported response")
        try:
            return json.loads(items[0]["text"])
        except (ValueError,TypeError,KeyError):
            raise ProviderError("Structured result was not JSON") from None


