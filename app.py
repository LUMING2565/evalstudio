import io, json, random, os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import select, func
from evalstudio.db import *
from evalstudio.core import *
from evalstudio.seed import seed

st.set_page_config(page_title='EvalStudio · 模型评测平台',page_icon='◈',layout='wide')
st.markdown('''<style>.block-container{max-width:1350px;padding-top:2rem} [data-testid="stMetric"]{background:#f5f7fb;border:1px solid #e5ebf5;border-radius:12px;padding:16px} h1,h2,h3{color:#152949} [data-testid="stSidebar"]{background:#edf2f9}</style>''',unsafe_allow_html=True)
PUBLIC = os.getenv('EVALSTUDIO_MODE', 'public').lower() != 'local'
if PUBLIC:
    if 'public_session_factory' not in st.session_state:
        factory = public_session_factory()
        # Store the factory only once initialization succeeded.
        with factory() as s: seed(s)
        st.session_state.public_session_factory = factory
    Session = st.session_state.public_session_factory
else:
    init_db()
    with Session() as s: seed(s)
st.sidebar.title('◈ EvalStudio')
st.sidebar.caption('LLM Benchmark & Evaluation Platform')
page=st.sidebar.radio('工作空间',['工作台 Dashboard','Benchmark 数据集','模型管理','评测任务','自动评测','人工评测','Bad Case 分析','评测报告','系统设置'])
st.sidebar.divider(); st.sidebar.caption('Public Demo · 会话临时数据' if PUBLIC else 'Local · SQLite 持久化')
if PUBLIC: st.sidebar.info('独立临时工作区：刷新或断开后可能重置，不保存个人信息。所有回答和评分均为 Demo。')

def all_(s, cls): return s.scalars(select(cls).order_by(cls.id.desc())).all()
def title(t,sub): st.title(t); st.caption(sub)
def version_label(s,v):
    d=s.get(Dataset,v.dataset_id); return f'{d.name} · v{v.version} · {d.source}'
def response_label(s,r):
    task=s.get(Task,r.task_id); sample=s.get(Sample,r.sample_id); model=s.get(Model,r.model_id)
    snap=next((x for x in task.config['models'] if x['id']==r.model_id),{})
    return f'#{r.id} · {task.name} · {snap.get("model_name", model.model_name if model else "未知")} · {sample.sample_id}'
def task_results(s, task_id=None):
    stmt=select(Judge,Response,Sample,Task).join(Response,Judge.response_id==Response.id).join(Sample,Response.sample_id==Sample.id).join(Task,Judge.task_id==Task.id)
    if task_id: stmt=stmt.where(Task.id==task_id)
    out=[]
    for j,r,sm,t in s.execute(stmt).all():
        model=next((m for m in t.config['models'] if m['id']==r.model_id),{})
        other=s.get(Response,j.other_response_id) if j.other_response_id else None
        other_model=next((m for m in t.config['models'] if other and m['id']==other.model_id),{})
        out.append(dict(task_id=t.id,task=t.name,source=t.source,version=t.version_id,created_at=t.created_at,mode=t.mode,model=model.get('model_name','未知'),model_id=model.get('model_id',''),sample_id=sm.sample_id,category=sm.category,question=sm.question,reference=sm.reference_answer,response=r.text,other_model=other_model.get('model_name',''),other_response=other.text if other else '',response_status=r.status,judge_status=j.status,score=j.score,winner=j.result.get('winner'),judge_version=j.judge_model_version,reason=j.result.get('reason',''),error=j.error))
    return pd.DataFrame(out)
def safe_csv(df):
    df=df.copy()
    for col in df.select_dtypes(include='object').columns:
        df[col]=df[col].map(lambda x: "'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x)
    return df
def task_selector(s,key='task'):
    tasks=all_(s,Task)
    if not tasks: st.info('暂无任务。'); return None
    # Streamlit may retain a previously selected ORM object across reruns. Rebind
    # by primary key to the current session so status mutations are persisted.
    selected=st.selectbox('选择任务',[x.id for x in tasks],format_func=lambda i:next(f'#{x.id} · {x.name} · {x.source} · {x.status}' for x in tasks if x.id==i),key=key)
    return s.get(Task,selected)

with Session() as s:
    if page=='工作台 Dashboard':
        title('EvalStudio Public Demo' if PUBLIC else '评测工作台','LLM Benchmark & Evaluation Platform · 从数据集到可追溯的模型评估。')
        if PUBLIC: st.info('无需注册：从左侧导航浏览示例、创建模拟评测并导出报告。所有样本和结果均为人工构造或模拟。')
        ds=all_(s,Dataset); versions=all_(s,DatasetVersion); models=all_(s,Model); tasks=all_(s,Task); bad=all_(s,BadCase)
        df=task_results(s); valid=df[(df.judge_status=='success') & df.score.notna()] if not df.empty else pd.DataFrame()
        cols=st.columns(6)
        vals=[len(ds),s.scalar(select(func.count(Sample.id))),len(models),sum(t.status in ('completed','completed_with_errors') for t in tasks),f'{valid.score.mean():.1f}' if not valid.empty else '—',len(bad)]
        for col,label,value in zip(cols,['数据集','版本样本总数','模型','已完成任务','平均分 / 100','Bad Case'],vals): col.metric(label,value)
        st.info('数据来源：Demo / Real Evaluation。平均分包含所有成功的逐条评分；不同任务可能重复评测同一数据，Pairwise 与失败结果不计分。')
        left,right=st.columns(2)
        with left:
            st.subheader('模型表现趋势')
            if not valid.empty:
                trend=valid.groupby(['task_id','task','model','source'],as_index=False).score.mean().sort_values('task_id')
                st.plotly_chart(px.line(trend,x='task_id',y='score',color='model',markers=True,hover_data=['task','source'],labels={'task_id':'任务编号','score':'平均分'}),use_container_width=True)
            else: st.caption('暂无可用评分。')
        with right:
            st.subheader('评测题型雷达')
            if not valid.empty:
                radar=valid.groupby(['model','category'],as_index=False).score.mean()
                st.plotly_chart(px.line_polar(radar,r='score',theta='category',color='model',line_close=True,range_r=[0,100]),use_container_width=True)
            else: st.caption('暂无可用评分。')
        st.subheader('Bad Case 分布')
        if bad: st.plotly_chart(px.bar(pd.DataFrame([{'分类':b.category} for b in bad]).value_counts().reset_index(name='数量'),x='分类',y='数量'),use_container_width=True)
        else: st.caption('暂无 Bad Case。')
        st.subheader('最近评测记录')
        st.dataframe(pd.DataFrame([{'任务':t.name,'来源':t.source,'模式':t.mode,'状态':t.status,'创建时间 UTC':t.created_at,'耗时（秒）':round(t.execution_time,2)} for t in tasks[:10]]),hide_index=True,use_container_width=True)

    elif page=='Benchmark 数据集':
        title('Benchmark 数据集','导入、校验与版本化管理；编辑或删除样本会生成新版本。')
        if not PUBLIC:
            with st.expander('导入新数据集或新版本',expanded=False):
                ds_options=all_(s,Dataset)
                target=st.selectbox('目标',['新建数据集']+[f'{d.id} · {d.name}' for d in ds_options])
                ds_name=st.text_input('新数据集名称') if target=='新建数据集' else ''
                upload=st.file_uploader('上传 CSV / JSONL / XLSX',type=['csv','jsonl','xlsx'])
                if upload:
                    try:
                        rows=parse_file(upload.name,upload.getvalue()); st.success(f'校验通过：{len(rows)} 条'); st.dataframe(pd.DataFrame(rows).head(10),hide_index=True)
                        if st.button('保存数据集版本',type='primary'):
                            if target=='新建数据集':
                                if not ds_name.strip(): raise ValueError('请输入数据集名称')
                                if s.scalar(select(Dataset).where(Dataset.name==ds_name.strip())): raise ValueError('数据集名称已存在')
                                d=Dataset(name=ds_name.strip(),source='Real'); s.add(d); s.flush()
                            else: d=s.get(Dataset,int(target.split(' · ')[0]))
                            make_version(s,d,rows); s.commit(); st.success('版本已保存'); st.rerun()
                    except ValueError as exc: st.error(str(exc))
        versions=all_(s,DatasetVersion)
        if versions:
            v=st.selectbox('数据集版本',versions,format_func=lambda x:version_label(s,x))
            samples=s.scalars(select(Sample).where(Sample.version_id==v.id).order_by(Sample.id)).all()
            data=pd.DataFrame([{f:getattr(x,f) for f in FIELDS} for x in samples],columns=FIELDS)
            st.caption(f'{len(data)} 条 · 分类统计')
            if not data.empty: st.dataframe(data.groupby('category').size().reset_index(name='数量'),hide_index=True)
            edited=st.data_editor(data,num_rows='fixed' if PUBLIC else 'dynamic',disabled=PUBLIC,hide_index=True,use_container_width=True,key=f'editor{v.id}')
            if not PUBLIC and st.button('将编辑保存为新版本'):
                try:
                    rows=parse_file('edited.csv',edited.to_csv(index=False).encode('utf-8'))
                    make_version(s,s.get(Dataset,v.dataset_id),rows); s.commit(); st.rerun()
                except ValueError as exc: st.error(str(exc))
            st.download_button('导出当前版本 CSV',safe_csv(data).to_csv(index=False).encode('utf-8-sig'),'benchmark.csv','text/csv')

    elif page=='模型管理':
        title('模型管理','配置 Mock 或 OpenAI-compatible API；密钥只从环境变量读取。')
        if PUBLIC:
            st.info('公开 Demo 仅提供只读 Mock 模型配置；真实 API 仅可在本地模式配置。')
            st.dataframe(pd.DataFrame([{'名称':m.model_name,'模型 ID':m.model_id,'类型':m.provider} for m in all_(s,Model)]),hide_index=True,use_container_width=True)
        else:
            models=all_(s,Model)
            choice=st.selectbox('模型配置',['新建模型']+[f'{m.id} · {m.model_name}' for m in models])
            m=None if choice=='新建模型' else s.get(Model,int(choice.split(' · ')[0]))
            with st.form('model_form'):
                provider=st.selectbox('Provider',['Mock','OpenAI-compatible'],index=0 if not m or m.provider=='Mock' else 1)
                name=st.text_input('模型名称',value=m.model_name if m else '')
                mid=st.text_input('model_id',value=m.model_id if m else '')
                base=st.text_input('base_url（以 /v1 结尾）',value=m.base_url if m else '')
                env=st.text_input('API Key 环境变量名',value=m.api_key_env if m else '')
                temp=st.number_input('temperature',0.0,2.0,float(m.temperature if m else 0.0),0.1)
                tokens=st.number_input('max_tokens',1,32768,int(m.max_tokens if m else 512))
                timeout=st.number_input('timeout（秒）',1,600,int(m.timeout if m else 30))
                save=st.form_submit_button('保存配置',type='primary')
                test=st.form_submit_button('测试连接')
            config=dict(provider=provider,model_name=name.strip(),model_id=mid.strip(),base_url=base.strip(),api_key_env=env.strip(),temperature=temp,max_tokens=tokens,timeout=timeout)
            if save or test:
                if not name.strip() or not mid.strip() or (provider!='Mock' and (not base.startswith(('https://','http://')) or not env.strip())): st.error('请填写名称、model_id；真实 API 还需要有效 URL 和密钥环境变量名。')
                elif test:
                    try: result=call_model(config,[{'role':'user','content':'请回复 OK'}],reference='OK'); st.success('连接成功：'+result[:300])
                    except Exception as exc: st.error(str(exc))
                else:
                    if m:
                        for k,val in config.items(): setattr(m,k,val)
                    else: s.add(Model(**config))
                    s.commit(); st.success('已保存'); st.rerun()
            if m:
                if st.button('删除模型配置'):
                    if s.scalar(select(Response.id).where(Response.model_id==m.id).limit(1)) or any(m.id in [x['id'] for x in t.config['models']] for t in all_(s,Task)): st.error('该模型已被任务引用，不能删除。')
                    else: s.delete(m); s.commit(); st.rerun()

    elif page=='评测任务':
        title('评测任务','创建可复现的任务配置；执行操作在「自动评测」页面。')
        vs=all_(s,DatasetVersion); ms=all_(s,Model); ps=all_(s,Prompt)
        if vs and ms and ps:
            with st.form('task'):
                name=st.text_input('任务名称')
                v=st.selectbox('数据集版本',vs,format_func=lambda x:version_label(s,x))
                chosen=st.multiselect('被评测模型',ms,format_func=lambda x:f'{x.model_name} · {x.provider} · {x.model_id}')
                mode=st.selectbox('评测模式',['Rule-based','LLM-as-a-Judge','Pairwise'])
                judge=st.selectbox('Judge 模型（规则模式忽略）',ms,format_func=lambda x:f'{x.model_name} · {x.provider} · {x.model_id}')
                prompt=st.selectbox('Prompt 版本',ps,format_func=lambda x:x.name)
                create=st.form_submit_button('创建任务',type='primary')
            if create:
                if not name.strip() or len(name)>100 or not chosen or (mode=='Pairwise' and len(chosen)!=2): st.error('请填写名称、选择模型；Pairwise 必须选择恰好两个模型。')
                elif PUBLIC and len(all_(s,Task)) >= 12: st.error('本次会话的任务数量已达上限。')
                else:
                    d=s.get(Dataset,v.dataset_id); jd=None if mode=='Rule-based' else model_dict(judge)
                    source='Demo' if d.source=='Demo' or any(m.provider=='Mock' for m in chosen) or (jd and jd['provider']=='Mock') else 'Real Evaluation'
                    s.add(Task(name=name.strip(),version_id=v.id,prompt_id=prompt.id,mode=mode,source=source,status='pending',config={'models':[model_dict(m) for m in chosen],'judge':jd})); s.commit(); st.success('任务已创建'); st.rerun()
        st.dataframe(pd.DataFrame([{'ID':t.id,'名称':t.name,'来源':t.source,'模式':t.mode,'状态':t.status,'版本 ID':t.version_id,'耗时':round(t.execution_time,2)} for t in all_(s,Task)]),hide_index=True,use_container_width=True)

    elif page=='自动评测':
        title('自动评测','同步运行批量推理与评分，调用失败单独记录，不计作零分。')
        task=task_selector(s)
        if task:
            st.json({'dataset_version':task.version_id,'prompt_version':task.prompt_id,'mode':task.mode,'status':task.status,'models':task.config['models'],'judge':task.config.get('judge')})
            if st.button('运行任务',type='primary',disabled=task.status!='pending'):
                try:
                    with st.spinner('正在逐条执行，请保持页面打开…'): run_task(s,task)
                    st.success('执行结束'); st.rerun()
                except Exception as exc:
                    s.rollback(); task=s.get(Task,task.id); task.status='failed'; s.commit(); st.error(f'任务中断：{exc}')
            df=task_results(s,task.id)
            if not df.empty: st.dataframe(df,hide_index=True,use_container_width=True)

    elif page=='人工评测':
        title('人工评测','保存多维度人工评分；Pairwise 匿名随机展示并记录映射。')
        task=task_selector(s)
        if task:
            rs=s.scalars(select(Response).where(Response.task_id==task.id,Response.status=='success')).all()
            if not rs: st.info('暂无可复核的成功回答。')
            else:
                if task.mode=='Pairwise':
                    unique_samples=list(dict.fromkeys(x.sample_id for x in rs))
                    selected_sample=st.selectbox('选择样本',unique_samples,format_func=lambda x:s.get(Sample,x).sample_id)
                    r=next(x for x in rs if x.sample_id==selected_sample)
                else:
                    r=st.selectbox('选择回答',rs,format_func=lambda x:response_label(s,x))
                sample=s.get(Sample,r.sample_id)
                st.write('**问题**',sample.question); st.write('**参考答案**',sample.reference_answer); st.write('**Rubrics**',sample.rubrics)
                other=None; mapping={}
                if task.mode=='Pairwise':
                    other=next((x for x in rs if x.sample_id==r.sample_id and x.model_id!=r.model_id),None)
                if other:
                    key=f'pair_{task.id}_{sample.id}'
                    if key not in st.session_state:
                        ids=[r.id,other.id]; random.SystemRandom().shuffle(ids); st.session_state[key]=ids
                    a,b=[s.get(Response,x) for x in st.session_state[key]]
                    st.write('**匿名回答 A**',a.text); st.write('**匿名回答 B**',b.text)
                    mapping={'A_response_id':a.id,'A_model_id':a.model_id,'B_response_id':b.id,'B_model_id':b.model_id}
                else: st.write('**模型回答**',r.text)
                with st.form('review'):
                    accuracy=st.slider('准确性',0,5,3); completeness=st.slider('完整性',0,5,3); instruction=st.slider('指令遵循',0,5,3)
                    winner=st.selectbox('人工比较结果',['未比较','A','B','tie']) if other else '未比较'
                    comment=st.text_area('评语',max_chars=1000); submitted=st.form_submit_button('保存人工评测')
                if submitted and PUBLIC and len(all_(s,Review)) >= 100: st.error('本次会话的人工评测数量已达上限。')
                elif submitted:
                    s.add(Review(response_id=r.id,other_response_id=other.id if other else None,scores={'准确性':accuracy,'完整性':completeness,'指令遵循':instruction,'winner':winner},comment=comment,mapping=mapping)); s.commit(); st.success('人工评测已保存')
                reviews=s.scalars(select(Review).where(Review.response_id==r.id).order_by(Review.id.desc())).all()
                if reviews: st.dataframe(pd.DataFrame([{'评分':x.scores,'评语':x.comment,'匿名映射':x.mapping,'时间 UTC':x.created_at} for x in reviews]),hide_index=True)

    elif page=='Bad Case 分析':
        title('Bad Case 分析','记录错误类型、严重程度与回归标记。')
        rs=s.scalars(select(Response).where(Response.status=='success').order_by(Response.id.desc())).all()
        if rs:
            r=st.selectbox('选择模型回答',rs,format_func=lambda x:response_label(s,x)); st.write(r.text)
            with st.form('bad'):
                category=st.selectbox('错误分类',CATEGORIES); severity=st.selectbox('严重程度',['低','中','高','严重'])
                description=st.text_area('问题描述',max_chars=1000); root=st.text_area('根因分析',max_chars=1000); suggestion=st.text_area('改进建议',max_chars=1000); regression=st.checkbox('加入回归测试集')
                submit=st.form_submit_button('保存 Bad Case')
            if submit:
                if not description.strip(): st.error('请填写问题描述')
                elif PUBLIC and len(all_(s,BadCase)) >= 100: st.error('本次会话的 Bad Case 数量已达上限。')
                else:
                    s.add(BadCase(response_id=r.id,category=validate_bad_case(category),severity=severity,description=description,root_cause=root,suggestion=suggestion,regression=regression)); s.commit(); st.success('已保存')
        bad=all_(s,BadCase)
        if bad:
            data=pd.DataFrame([{'ID':b.id,'回答 ID':b.response_id,'分类':b.category,'严重程度':b.severity,'描述':b.description,'根因':b.root_cause,'建议':b.suggestion,'回归':b.regression} for b in bad]); st.dataframe(data,hide_index=True,use_container_width=True)
            st.download_button('导出回归测试集 CSV',safe_csv(data[data['回归']]).to_csv(index=False).encode('utf-8-sig'),'regression_cases.csv','text/csv')

    elif page=='评测报告':
        title('评测报告','按实际成功的评分计算；Pairwise 单独统计。')
        task=task_selector(s)
        if task:
            df=task_results(s,task.id)
            if df.empty: st.info('任务尚无结果。')
            else:
                scored=df[(df.judge_status=='success') & df.score.notna()]
                st.caption(f'来源：{task.source} · 数据集版本 ID：{task.version_id} · 模式：{task.mode} · Prompt ID：{task.prompt_id}')
                st.write('评分状态',df.judge_status.value_counts().to_dict())
                if not scored.empty:
                    st.subheader('模型排名'); st.dataframe(scored.groupby('model',as_index=False).agg(平均分=('score','mean'),评分数=('score','size')).sort_values('平均分',ascending=False),hide_index=True)
                    st.subheader('题型表现'); st.dataframe(scored.groupby(['model','category'],as_index=False).agg(平均分=('score','mean'),评分数=('score','size')),hide_index=True)
                task_response_ids=set(s.scalars(select(Response.id).where(Response.task_id==task.id)).all())
                human=[x for x in all_(s,Review) if x.response_id in task_response_ids]
                human_df=pd.DataFrame([x.scores for x in human])
                if not human_df.empty:
                    st.subheader('人工评测维度（0–5 分）')
                    st.dataframe(human_df[['准确性','完整性','指令遵循']].mean().rename('平均分').reset_index(names='维度'),hide_index=True)
                    comparisons=[]
                    for review in human:
                        result=s.scalar(select(Judge).where(Judge.response_id==review.response_id,Judge.status=='success',Judge.score.is_not(None)))
                        if result and all(k in review.scores for k in ('准确性','完整性','指令遵循')):
                            h=sum(review.scores[k] for k in ('准确性','完整性','指令遵循')) / 3 * 20
                            comparisons.append({'回答 ID':review.response_id,'人工换算分':round(h,2),'自动分':result.score,'差值（人工−自动）':round(h-result.score,2)})
                    if comparisons:
                        st.subheader('人机评分差异')
                        st.caption('人工三维均值按 5 分制换算为百分制，仅为启发式对照；不等同于评测者一致性分析。')
                        st.dataframe(pd.DataFrame(comparisons),hide_index=True,use_container_width=True)
                if task.mode=='Pairwise':
                    st.caption(f"A：{task.config['models'][0]['model_name']} · B：{task.config['models'][1]['model_name']}")
                    st.write('Pairwise 胜率（含平局分母）',pair_stats(df[df.judge_status=='success'].winner.tolist()))
                task_bad=[b for b in all_(s,BadCase) if (s.get(Response,b.response_id) and s.get(Response,b.response_id).task_id==task.id)]
                st.write('Bad Case 统计',pd.Series([b.category for b in task_bad],dtype='str').value_counts().to_dict())
                st.subheader('版本对比（按任务、模型聚合）')
                global_df=task_results(s)
                if not global_df.empty:
                    g=global_df[(global_df.judge_status=='success') & global_df.score.notna()]
                    if not g.empty: st.dataframe(g.groupby(['version','task','model','source'],as_index=False).agg(平均分=('score','mean'),评分数=('score','size')),hide_index=True)
                export=safe_csv(df); st.dataframe(export,hide_index=True,use_container_width=True)
                c1,c2,c3=st.columns(3)
                c1.download_button('导出 CSV',export.to_csv(index=False).encode('utf-8-sig'),'report.csv','text/csv')
                buf=io.BytesIO()
                with pd.ExcelWriter(buf,engine='openpyxl') as writer: export.to_excel(writer,index=False,sheet_name='results')
                c2.download_button('导出 Excel',buf.getvalue(),'report.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                md=f'# EvalStudio 评测报告\n\n任务：{task.name}\n\n来源：{task.source}\n\n模式：{task.mode}\n\n评分状态：{df.judge_status.value_counts().to_dict()}\n\n'
                if not scored.empty:
                    md+='## 模型平均分\n\n'+''.join(f'- {k}: {v:.2f}\n' for k,v in scored.groupby('model').score.mean().items())
                if task.mode=='Pairwise': md+='\n## Pairwise\n\n'+str(pair_stats(df[df.judge_status=='success'].winner.tolist()))+'\n'
                md+='\n## Bad Case\n\n'+str(pd.Series([b.category for b in task_bad],dtype='str').value_counts().to_dict())+'\n'
                c3.download_button('导出 Markdown',md.encode('utf-8'),'report.md','text/markdown')

    else:
        title('系统设置','查看存储和 Prompt 版本。')
        if PUBLIC:
            st.info('公开 Demo 不读取或提供 API Key 配置。数据只保存在当前独立临时会话中。')
        else:
            st.write('数据库路径',DB)
            st.info('API Key 只通过运行进程的环境变量读取，不保存在数据库中。修改环境变量后请重启 Streamlit。')
            with st.form('prompt'):
                name=st.text_input('新 Prompt 版本名称'); content=st.text_area('系统 Prompt')
                if st.form_submit_button('新增 Prompt 版本'):
                    if not name.strip() or not content.strip(): st.error('名称和内容不能为空')
                    else: s.add(Prompt(name=name.strip(),content=content.strip())); s.commit(); st.success('已保存'); st.rerun()
            st.dataframe(pd.DataFrame([{'ID':p.id,'名称':p.name,'内容':p.content} for p in all_(s,Prompt)]),hide_index=True,use_container_width=True)
