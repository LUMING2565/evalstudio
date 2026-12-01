import io, json, os, time, re
import pandas as pd
import requests
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from .db import *

FIELDS = ['sample_id','category','question','reference_answer','rubrics','difficulty','tags','split']
CATEGORIES = ['事实错误','逻辑错误','指令偏离','内容遗漏','专业错误','幻觉','格式错误','其他']
class SampleSchema(BaseModel):
    sample_id: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=10000)
    reference_answer: str = Field(min_length=1, max_length=10000)
    rubrics: str = Field(min_length=1, max_length=10000)
    difficulty: str = Field(min_length=1, max_length=200)
    tags: str = ''
    split: str = Field(min_length=1, max_length=200)

def parse_file(name, data):
    try:
        if len(data)>10*1024*1024: raise ValueError('文件不能超过 10 MB')
        if name.lower().endswith('.csv'): df=pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
        elif name.lower().endswith('.jsonl'): df=pd.read_json(io.BytesIO(data), lines=True, dtype=str).fillna('')
        elif name.lower().endswith('.xlsx'): df=pd.read_excel(io.BytesIO(data), dtype=str).fillna('')
        else: raise ValueError('仅支持 CSV、JSONL 和 XLSX')
        missing=set(FIELDS)-set(df.columns)
        if missing: raise ValueError('缺少字段：' + ', '.join(sorted(missing)))
        if df.empty or len(df)>10000: raise ValueError('数据须为 1–10000 条')
        rows=[]
        for i, row in enumerate(df[FIELDS].to_dict('records'), 2):
            try: rows.append(SampleSchema(**{k:str(v).strip() for k,v in row.items()}).model_dump())
            except ValidationError as exc: raise ValueError(f'第 {i} 行字段无效：{exc.errors()[0]["loc"][0]}') from exc
        ids=[r['sample_id'] for r in rows]
        if len(set(ids)) != len(ids): raise ValueError('sample_id 重复，请修正后导入')
        return rows
    except ValueError: raise
    except Exception as exc: raise ValueError(f'文件解析失败：{exc}') from exc

def rule_score(answer, reference):
    norm=lambda x: re.sub(r'\s+', '', x).casefold()
    return 100.0 if norm(answer)==norm(reference) else 0.0

def pair_stats(results):
    counts={'A':0,'B':0,'tie':0}
    for r in results:
        if r in counts: counts[r]+=1
    total=sum(counts.values())
    return {**counts, 'total':total, 'a_win_rate':counts['A']/total if total else None, 'b_win_rate':counts['B']/total if total else None}

def validate_bad_case(category):
    if category not in CATEGORIES: raise ValueError('无效的错误分类')
    return category

def call_model(model, messages, reference='', index=0):
    if model['provider']=='Mock':
        # Simulated outputs intentionally use GT; never presented as real model inference.
        n = (index + model.get('mock_variant', 0)) % 10
        if n >= 5: return reference
        return ['【Demo 模拟回答·事实错误】这是描述降水量的单位。',
                '【Demo 模拟回答·内容遗漏】这是一个语言学概念。',
                '【Demo 模拟回答·指令偏离】先说一个无关例子，然后不回答问题。',
                '【Demo 模拟回答·逻辑错误】有声音就必然有语义，因此结论成立。',
                '【Demo 模拟回答·幻觉】2024 年虚构语音委员会规定了这个定义。'][n]
    if os.getenv('EVALSTUDIO_MODE', 'public').lower() != 'local':
        raise RuntimeError('公开 Demo 禁止调用外部模型 API')
    key=os.getenv(model['api_key_env'], '')
    if not key: raise RuntimeError('环境变量中未找到 API Key：'+model['api_key_env'])
    url=model['base_url'].rstrip('/') + '/chat/completions'
    try:
        resp=requests.post(url, headers={'Authorization':'Bearer '+key}, json={'model':model['model_id'],'messages':messages,'temperature':model['temperature'],'max_tokens':model['max_tokens']}, timeout=model['timeout'])
        resp.raise_for_status()
        result=resp.json()['choices'][0]['message']['content']
        if not isinstance(result,str) or not result.strip(): raise ValueError('响应内容为空')
        return result
    except Exception as exc:
        # Do not log keys, response bodies or headers.
        raise RuntimeError('API 请求失败：'+type(exc).__name__) from exc

def model_dict(m):
    return {k:getattr(m,k) for k in ['id','provider','model_name','model_id','base_url','api_key_env','temperature','max_tokens','timeout']}

def parse_judge(text, pair=False):
    text=text.strip()
    if text.startswith('```'): text=re.sub(r'^```(?:json)?\s*|\s*```$', '', text, flags=re.I)
    data=json.loads(text)
    if not isinstance(data,dict): raise ValueError('Judge 输出不是 JSON 对象')
    if pair:
        if data.get('winner') not in ['A','B','tie']: raise ValueError('winner 必须为 A、B 或 tie')
    else:
        score=data.get('score')
        if isinstance(score,bool) or not isinstance(score,(int,float)) or not 0<=score<=100: raise ValueError('score 必须为 0–100 的数字')
    return data

def make_version(s, dataset, rows):
    versions=s.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id==dataset.id)).all()
    v=DatasetVersion(dataset_id=dataset.id,version=max([x.version for x in versions],default=0)+1)
    s.add(v); s.flush()
    s.add_all([Sample(version_id=v.id,**row) for row in rows]); s.flush()
    return v

def run_task(s, task):
    if task.status!='pending': raise ValueError('只能运行待执行任务')
    task.status='running'; s.commit(); started=time.monotonic()
    config=task.config; samples=s.scalars(select(Sample).where(Sample.version_id==task.version_id).order_by(Sample.id)).all()
    prompt=s.get(Prompt,task.prompt_id)
    errors=0
    for idx, sample in enumerate(samples):
        responses=[]
        for mi, model in enumerate(config['models']):
            t=time.monotonic()
            try:
                answer=call_model({**model,'mock_variant':mi}, [{'role':'system','content':prompt.content},{'role':'user','content':sample.question}],sample.reference_answer,idx)
                r=Response(task_id=task.id,sample_id=sample.id,model_id=model['id'],text=answer,status='success',execution_time=time.monotonic()-t)
            except Exception as exc:
                r=Response(task_id=task.id,sample_id=sample.id,model_id=model['id'],text='',status='model_failed',error=str(exc),execution_time=time.monotonic()-t); errors+=1
            s.add(r); s.flush(); responses.append(r)
        if task.mode=='Pairwise':
            if len(responses)!=2: raise ValueError('Pairwise 必须选择两个模型')
            if any(r.status!='success' for r in responses):
                s.add(Judge(task_id=task.id,response_id=responses[0].id,other_response_id=responses[1].id,status='model_failed',score=None,result={},judge_model_version=config['judge']['model_id'],error='模型回答失败'))
                continue
            judge=config['judge']
            try:
                if judge['provider']=='Mock':
                    a=rule_score(responses[0].text,sample.reference_answer); b=rule_score(responses[1].text,sample.reference_answer)
                    result={'winner':'A' if a>b else 'B' if b>a else 'tie','reason':'Demo：按精确匹配模拟比较'}
                else:
                    question=f'问题：{sample.question}\n参考答案：{sample.reference_answer}\n评分标准：{sample.rubrics}\n回答 A：{responses[0].text}\n回答 B：{responses[1].text}\n只输出 JSON：{{"winner":"A/B/tie","reason":"理由"}}，winner 只能是 A、B 或 tie。'
                    result=parse_judge(call_model(judge,[{'role':'user','content':question}]),True)
                s.add(Judge(task_id=task.id,response_id=responses[0].id,other_response_id=responses[1].id,status='success',score=None,result=result,judge_model_version=judge['model_id']))
            except Exception as exc:
                errors+=1; s.add(Judge(task_id=task.id,response_id=responses[0].id,other_response_id=responses[1].id,status='judge_failed',score=None,result={},judge_model_version=judge['model_id'],error=str(exc)))
        else:
            for r in responses:
                judge=config.get('judge')
                jversion=judge['model_id'] if judge else 'rule-v1'
                if r.status!='success':
                    s.add(Judge(task_id=task.id,response_id=r.id,status='model_failed',score=None,result={},judge_model_version=jversion,error='模型回答失败')); continue
                try:
                    if task.mode=='Rule-based': result={'score':rule_score(r.text,sample.reference_answer),'method':'exact_match_v1'}
                    elif judge['provider']=='Mock': result={'score':rule_score(r.text,sample.reference_answer),'reason':'Demo：按精确匹配模拟评分'}
                    else:
                        q=f'问题：{sample.question}\n参考答案：{sample.reference_answer}\n评分标准：{sample.rubrics}\n待评回答：{r.text}\n只输出 JSON 对象，包含 0–100 数字 score 和字符串 reason。'
                        result=parse_judge(call_model(judge,[{'role':'user','content':q}]))
                    s.add(Judge(task_id=task.id,response_id=r.id,status='success',score=result['score'],result=result,judge_model_version=jversion))
                except Exception as exc:
                    errors+=1; s.add(Judge(task_id=task.id,response_id=r.id,status='judge_failed',score=None,result={},judge_model_version=jversion,error=str(exc)))
        s.commit()
    task.execution_time=time.monotonic()-started; task.status='completed_with_errors' if errors else 'completed'; s.commit()
