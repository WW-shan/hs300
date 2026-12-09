#!/usr/bin/env python3
"""Build research_ep_gated_v1 v2 for the R652A cash-quality high-return candidate."""
from pathlib import Path
import hashlib, json, sys
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))
from app.factor_research.fingerprints import content_hash
from app.factor_research.models import FactorSetVersion
from app.factor_research.sets import FactorSetStore,_version_hash_payload

DATA=ROOT/'data'; SET='research_ep_gated_v1'; STORE=FactorSetStore(DATA)
V1=DATA/'factor_research/sets'/SET/'versions/v0001.json'; V2=DATA/'factor_research/sets'/SET/'versions/v0002.json'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def side(p):p.with_name(p.name+'.sha256').write_text(f'{sha(p)}  {p.name}\n',encoding='ascii')
if V2.exists(): raise SystemExit(f'immutable v2 already exists: {V2}')
v1=json.loads(V1.read_text()); before=sha(V1)
member={
 'factor_id':'uf_cash_quality','factor_version':1,
 'definition_fingerprint':'sha256:4c5ee6321450bddc1f797d483d730184bb483cd20831c5e2602e9b31f4795a5f5f'.replace('4c5ee6321450bddc1f797d483d730184bb483cd20831c5e2602e9b31f4795a5f5f','4c5ee6321450bddc1f797d483d730184bb483cd20831c5e2602e9b31f4795a5f'),
 'reference_kind':'registered_factor','role':'alpha','membership_status':'watch','direction':'high','weight':0.25,'research_only':True,
 'rationale':'R652A cash_quality_residual_w0p25 高收益候选：full 2x 年化 22.17%、MDD -13.21%、Sharpe 1.41、PF 2.61；validation -4.90%，仅作 watch research-only，不激活。',
 'evidence_refs':[{'kind':'risk_reward_source_result','path':'factor_research/research/r652a_factor_reuse_residual_grid_result.json','sha256':'sha256:1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65'}]}
members=[*v1['members'],member]
payload={**{k:v for k,v in v1.items() if k!='content_sha256'},'version':2,'parent_version':1,'created_at':datetime.now(timezone.utc).isoformat(),'change_reason':'R657 登记 cash-quality 0.25 research-only 高收益候选；v1 EP 权重不变，watch、active_version=null。','members':members}
payload['content_sha256']=content_hash(_version_hash_payload(payload),'content_sha256')
version=FactorSetVersion.model_validate(payload)
STORE._validate_members(version.members,active_head=False)
# Write immutable version and ledger version record without mutating the v1 bytes.
V2.parent.mkdir(parents=True,exist_ok=True)
V2.write_text(json.dumps(version.model_dump(mode='json'),ensure_ascii=False,indent=2,sort_keys=True)+'\n');side(V2)
STORE.ledger.append('set_version_created',payload={'set_id':SET,'set_version':2,'catalog_snapshot_id':v1['catalog_snapshot_id'],'reason':payload['change_reason'],'input_fingerprints':{'content_sha256':payload['content_sha256']}})
head=STORE.head(SET);token=STORE._head_token(head)
STORE.set_head(SET,'watch',2,token,'登记 R657 cash-quality 高收益候选，watch/research-only')
assert sha(V1)==before, 'v1 bytes changed'
print(json.dumps({'v2':str(V2.relative_to(ROOT)),'content_sha256':payload['content_sha256'],'head':STORE.head(SET).model_dump(mode='json')},ensure_ascii=False,indent=2,default=str))
