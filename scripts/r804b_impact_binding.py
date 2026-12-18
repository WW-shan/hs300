"""Build reviewed R804B preregistrations without touching R804 bytes."""
from __future__ import annotations
import copy, hashlib, json, importlib.util
from pathlib import Path
from typing import Any
ROOT=Path(__file__).resolve().parents[1]
R804=ROOT/'scripts/research_r804_execution_macro_impact.py'
ARTIFACT=ROOT/'data/factor_research/research/r803_real_input_macro_bindings_artifact.json'
def sha256(p:Path)->str:return hashlib.sha256(p.read_bytes()).hexdigest()
def canonical(v:Any)->str:return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def _load_r804():
 spec=importlib.util.spec_from_file_location('r804_frozen_builder',R804); assert spec and spec.loader
 m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def payloads(root:Path=ROOT)->dict[str,dict[str,Any]]:
 frozen=_load_r804().preregistration_payloads(root); artifact=json.loads(ARTIFACT.read_text(encoding='utf-8')); artifact_sha=sha256(ARTIFACT); out={}
 for old_id,new_id,runner in [('T-R714','T-R714B','scripts/research_r804b_terminal_impact.py'),('M-R775','M-R775B','scripts/research_r804b_macro_impact.py')]:
  p=copy.deepcopy(frozen[old_id]); p['research_id']=new_id; p['runner']=runner; p['runner_sha256']=sha256(root/runner); p['created_at']='2026-12-18T00:00:00+00:00'
  p['parameters']['freeze_only_pending']=True; p['parameters']['run_status']='blocked_pending_research_review_and_verified_push'; p['gates']['execution_enabled']=False; p['gates']['run_status']='blocked_pending_research_review_and_verified_push'
  p['input_hashes']['r803_real_input_binding_artifact_sha256']=artifact_sha
  p['parameters']['r803_real_input_binding']={'artifact_sha256':artifact_sha,'artifact_content_sha256':artifact.get('content_sha256'),'historical_pit_pass':False,'macro_source_value_sha256':artifact.get('fingerprints',{}).get('macro_source_value_sha256',{}),'status':'required' if old_id=='M-R775' else 'contextual_binding'}
  p['gates']['known_limits']=list(p.get('gates',{}).get('known_limits',[]))+['R804B is frozen pending review and remote verification; no return, IC, matching, account, order, publication, or activation has run.']
  out[new_id]=p
 return out
def write(root:Path=ROOT)->dict[str,str]:
 result={}
 for rid,p in payloads(root).items():
  fn='r804b_t_r714_terminal_impact_preregistration.json' if rid=='T-R714B' else 'r804b_m_r775_macro_impact_preregistration.json'; path=root/'data/factor_research/research'/fn
  if path.exists(): raise FileExistsError(path)
  raw=(json.dumps(p,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode(); path.write_bytes(raw); path.with_name(path.name+'.sha256').write_text(hashlib.sha256(raw).hexdigest()+'  '+path.name+'\n',encoding='utf-8'); result[rid]=path.relative_to(root).as_posix()
 return result
if __name__=='__main__': print(json.dumps(write(),ensure_ascii=False,sort_keys=True))
