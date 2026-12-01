import json
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from evalstudio.db import Base, Dataset, DatasetVersion, Sample, Model, Prompt, Task, Response, Judge, Review, BadCase, public_session_factory
from evalstudio.core import parse_file, rule_score, pair_stats, validate_bad_case, make_version, model_dict, run_task, call_model
from evalstudio.seed import demo_rows, seed

def csv_bytes(rows):
    import pandas as pd
    return pd.DataFrame(rows).to_csv(index=False).encode()

def test_import_formats():
    rows=demo_rows()[:2]
    assert len(parse_file('data.csv',csv_bytes(rows)))==2
    assert len(parse_file('data.jsonl',('\n'.join(json.dumps(x,ensure_ascii=False) for x in rows)).encode()))==2
    import io, pandas as pd
    b=io.BytesIO(); pd.DataFrame(rows).to_excel(b,index=False)
    assert len(parse_file('data.xlsx',b.getvalue()))==2

def test_invalid_imports():
    rows=demo_rows()[:2]; rows[1]['sample_id']=rows[0]['sample_id']
    with pytest.raises(ValueError,match='重复'): parse_file('x.csv',csv_bytes(rows))
    rows[1]['sample_id']='new'; rows[0]['question']=''
    with pytest.raises(ValueError): parse_file('x.csv',csv_bytes(rows))
    with pytest.raises(ValueError): parse_file('x.csv',b'wrong,columns\na,b')

def test_rule_and_pairwise():
    assert rule_score(' A b ', 'ab')==100
    assert rule_score('abc','abd')==0
    result=pair_stats(['A','B','tie','A',None])
    assert result['total']==4 and result['a_win_rate']==.5

def test_bad_case_categories():
    assert validate_bad_case('幻觉')=='幻觉'
    with pytest.raises(ValueError): validate_bad_case('无效')

def test_api_failure_no_key(monkeypatch):
    monkeypatch.setenv('EVALSTUDIO_MODE','local')
    monkeypatch.delenv('EVAL_TEST_MISSING_KEY',raising=False)
    with pytest.raises(RuntimeError,match='环境变量'):
        call_model(dict(provider='OpenAI-compatible',api_key_env='EVAL_TEST_MISSING_KEY',base_url='https://example.invalid',model_id='x',temperature=0,max_tokens=10,timeout=1),[])

def test_persistence_and_model_failure(tmp_path,monkeypatch):
    monkeypatch.setenv('EVALSTUDIO_MODE','local')
    engine=create_engine('sqlite:///'+str(tmp_path/'test.db'))
    Base.metadata.create_all(engine); Sessions=sessionmaker(engine,expire_on_commit=False)
    with Sessions() as s:
        d=Dataset(name='测试',source='Real'); s.add(d); s.flush(); v=make_version(s,d,demo_rows()[:2])
        m=Model(provider='OpenAI-compatible',model_name='missing',model_id='x',base_url='https://example.invalid/v1',api_key_env='NO_TEST_KEY',temperature=0,max_tokens=20,timeout=1)
        p=Prompt(name='v1',content='test'); s.add_all([m,p]); s.flush()
        t=Task(name='test',version_id=v.id,prompt_id=p.id,mode='Rule-based',status='pending',source='Real Evaluation',config={'models':[model_dict(m)],'judge':None})
        s.add(t); s.commit(); tid=t.id
        monkeypatch.delenv('NO_TEST_KEY',raising=False); run_task(s,t)
    with Sessions() as s:
        assert s.get(Task,tid).status=='completed_with_errors'
        assert len(s.scalars(select(Sample)).all())==2
        assert all(x.status=='model_failed' for x in s.scalars(select(Response)).all())
        judges=s.scalars(select(Judge)).all()
        assert all(x.status=='model_failed' and x.score is None for x in judges)

def test_judge_failure_is_not_zero(tmp_path,monkeypatch):
    monkeypatch.setenv('EVALSTUDIO_MODE','local')
    engine=create_engine('sqlite:///'+str(tmp_path/'judge.db')); Base.metadata.create_all(engine); Sessions=sessionmaker(engine,expire_on_commit=False)
    with Sessions() as s:
        d=Dataset(name='d',source='Demo'); s.add(d); s.flush(); v=make_version(s,d,demo_rows()[:1])
        m=Model(provider='Mock',model_name='m',model_id='m',base_url='',api_key_env='',temperature=0,max_tokens=20,timeout=1)
        p=Prompt(name='v1',content='test'); s.add_all([m,p]); s.flush()
        judge={'provider':'OpenAI-compatible','model_id':'judge','api_key_env':'MISSING_JUDGE','base_url':'https://example.invalid/v1','temperature':0,'max_tokens':20,'timeout':1}
        t=Task(name='t',version_id=v.id,prompt_id=p.id,mode='LLM-as-a-Judge',status='pending',source='Demo',config={'models':[model_dict(m)],'judge':judge}); s.add(t); s.commit()
        monkeypatch.delenv('MISSING_JUDGE',raising=False); run_task(s,t)
        result=s.scalar(select(Judge)); assert result.status=='judge_failed' and result.score is None

def test_public_rejects_remote_api(monkeypatch):
    monkeypatch.setenv('EVALSTUDIO_MODE','public')
    monkeypatch.setenv('TEST_PRIVATE_KEY','secret')
    with pytest.raises(RuntimeError, match='禁止'):
        call_model({'provider':'OpenAI-compatible','api_key_env':'TEST_PRIVATE_KEY','base_url':'https://example.invalid','model_id':'x','temperature':0,'max_tokens':10,'timeout':1},[])

def test_demo_seed_idempotent_and_complete(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'demo.db')); Base.metadata.create_all(engine); Sessions=sessionmaker(engine,expire_on_commit=False)
    with Sessions() as s:
        seed(s); seed(s)
        assert len(s.scalars(select(Dataset)).all())==1
        assert len(s.scalars(select(Sample)).all())==100
        assert len(s.scalars(select(Model)).all())==3
        assert len(s.scalars(select(Review)).all())==5
        assert len(s.scalars(select(BadCase)).all())==5
        assert {t.mode for t in s.scalars(select(Task)).all()}=={'Rule-based','Pairwise'}
        assert len(s.scalars(select(Judge).where(Judge.other_response_id.is_not(None))).all())==100

def test_public_sessions_are_isolated():
    left, right = public_session_factory(), public_session_factory()
    with left() as s:
        s.add(Dataset(name='private-to-left',source='Demo')); s.commit()
    with right() as s:
        assert s.scalar(select(Dataset).where(Dataset.name=='private-to-left')) is None
