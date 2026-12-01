from sqlalchemy import select
from .db import *
from .core import make_version, model_dict, run_task

CONCEPTS=[('音位','能够区别意义的最小语音单位'),('音素','从音质角度划分的最小语音单位'),('声调','具有区别词义作用的音高变化'),('元音','气流通过声道时不受明显阻碍形成的音'),('辅音','气流通过声道时受到阻碍形成的音'),('基频','声带振动的基本频率'),('共振峰','声道共振形成的频谱能量峰'),('VOT','从塞音释放到声带开始周期振动的时间'),('音节','由一个响度核心及其周围音段构成的语音单位'),('语调','跨越较大话语单位的音高变化'),('语流音变','语音在连续言语中发生的变化'),('同化','相邻语音在某些特征上变得相似'),('异化','相邻或相近语音的某些特征变得不同'),('语料库','按一定原则收集并组织的语言材料集合'),('标注一致性','不同标注者对同一材料标注的一致程度'),('最小对立体','仅一个语音单位不同且意义不同的一对词'),('响度','听觉上感知到的声音强弱'),('音高','听觉上感知到的声音高低'),('语速','单位时间内言语单位的数量'),('停顿','言语中相对静默或发声中断的时段')]
def demo_rows():
    rows=[]
    for i,(term,definition) in enumerate(CONCEPTS):
        prompts=[('专业知识',f'请写出“{term}”的简要定义。',definition),('事实理解',f'判断：{term}指{definition}。只回答正确或错误。','正确'),('逻辑推理',f'已知某概念定义为“{definition}”，在备选项“{term}、降水量”中，应选哪一项？只写概念名称。',term),('指令遵循',f'请仅输出两个字“正确”，不要输出其他内容。背景词：{term}。','正确'),('文本分析',f'文本：“{term}是{definition}。”请从文本中提取被定义的术语，只输出术语。',term)]
        for j,(cat,q,answer) in enumerate(prompts):
            rows.append(dict(sample_id=f'demo-{i*5+j+1:03}',category=cat,question=q,reference_answer=answer,rubrics='准确性：与参考答案一致；完整性：覆盖问题要求；指令遵循：遵守输出格式。各项人工评分 0–5。规则评分仅比较精确匹配。',difficulty='基础',tags=term,split='demo'))
    return rows

def seed(s):
    if s.scalar(select(Dataset.id).limit(1)) is not None: return
    ds=Dataset(name='中文语言学 Benchmark（Demo）',source='Demo'); s.add(ds); s.flush()
    v=make_version(s,ds,demo_rows())
    models=[Model(provider='Mock',model_name=f'Demo Model {label}',model_id=f'mock-{label.lower()}',base_url='',api_key_env='',temperature=0,max_tokens=512,timeout=30) for label in ('A','B','C')]
    s.add_all(models); p=Prompt(name='default-v1',content='请准确、简洁地回答用户问题，并遵循输出格式要求。'); s.add(p); s.flush()
    task=Task(name='Demo · 规则评测示例',version_id=v.id,prompt_id=p.id,mode='Rule-based',status='pending',source='Demo',config={'models':[model_dict(m) for m in models],'judge':None})
    s.add(task); s.commit(); run_task(s,task)
    # Example annotations are hand-authored synthetic data, not empirical findings.
    responses=s.scalars(select(Response).where(Response.task_id==task.id).order_by(Response.id)).all()
    categories=['事实错误','内容遗漏','指令偏离','逻辑错误','幻觉']
    descriptions=['将语言学概念错误关联降水量。','回答缺少定义的关键内容。','未按题目指令作答。','由无关前提推出结论。','编造参考答案中不存在的内容。']
    bad_responses=[]
    for label in ['事实错误','内容遗漏','指令偏离','逻辑错误','幻觉']:
        bad_responses.append(next(r for r in responses if label in r.text))
    for i,r in enumerate(bad_responses):
        s.add(BadCase(response_id=r.id,category=categories[i],severity='中',description=descriptions[i],root_cause='Demo：用于展示分析字段',suggestion='Demo：复核参考答案和输出约束',regression=True))
        s.add(Review(response_id=r.id,scores={'准确性':1,'完整性':2,'指令遵循':2,'winner':'未比较'},comment='Demo 人工评分示例，非真实标注。',mapping={}))
    s.commit()
    pair=Task(name='Demo · Pairwise 比较示例',version_id=v.id,prompt_id=p.id,mode='Pairwise',status='pending',source='Demo',config={'models':[model_dict(models[0]),model_dict(models[1])],'judge':model_dict(models[2])})
    s.add(pair); s.commit(); run_task(s,pair)
