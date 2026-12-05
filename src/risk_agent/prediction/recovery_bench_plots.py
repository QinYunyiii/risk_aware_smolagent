"""Standalone scientific figures, derived only from persisted OOF/branch results."""
from __future__ import annotations

import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import precision_recall_curve,roc_curve


def make_plots(output: Path, result: dict, pairs: dict, policies: dict, batch: dict) -> None:
    directory=output/'figures';directory.mkdir(exist_ok=False)
    plt.rcParams.update({'font.size':10,'figure.dpi':140,'savefig.bbox':'tight','svg.hashsalt':'recovery-bench-v1'})
    def save(fig,name):
        svg=directory/(name+'.svg')
        fig.savefig(svg,metadata={'Date':None})
        # Matplotlib emits trailing spaces inside multiline path attributes.
        # Newlines remain XML/path whitespace, preserving the rendered geometry.
        svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
        fig.savefig(directory/(name+'.png'))
        plt.close(fig)
    def diagram(name,boxes,arrows,title):
        fig,ax=plt.subplots(figsize=(10,3.5));ax.set_xlim(0,10);ax.set_ylim(0,4);ax.axis('off')
        for x,y,text in boxes:
            ax.text(x,y,text,ha='center',va='center',bbox={'boxstyle':'round,pad=.6','fc':'#eaf2ff','ec':'#355887'})
        for start,end in arrows:
            ax.annotate('',xy=end,xytext=start,arrowprops={'arrowstyle':'->','color':'#355887'})
        ax.set_title(title);save(fig,name)
    diagram('architecture',[(1.4,2,'Local Agent\nsmolagents'),(5,2,'TLS + budgets\nidentity admission'),
        (8.5,2,'Existing remote\nQwen3-8B'),(1.4,.5,'Local tools / faults'),(5,.5,'Checkpoint v2\nRestore / Verifier')],
        [((2.5,2),(3.5,2)),((6.5,2),(7.3,2)),((1.4,1.5),(1.4,1)),((2.5,.5),(3.5,.5))],
        'Recovery-Bench: local execution, remote inference')
    diagram('risk_model',[(1.4,2,'18 decision-time\npublic features'),(5,2,'Template OOF\n4 fixed models'),
        (8.5,2,'p(failure)\np(success)=1-p'),(5,.5,'Train-fold preprocessing\nNo future/hidden inputs')],
        [((2.6,2),(3.6,2)),((6.4,2),(7.5,2)),((5,1),(5,1.5))],
        'Risk prediction: exploratory Train OOF, no Test claim')
    diagram('three_actions',[(1.4,2,'Same checkpoint\nindependent Restore'),(5,3,'CONTINUE: original input'),
        (5,2,'REPLAN: public context'),(5,1,'RETRY: safe + fresh ID'),(8.7,2,'Same verifier\npaired outcomes')],
        [((2.6,2),(3.4,y)) for y in (1,2,3)]+[((6.7,y),(7.9,2)) for y in (1,2,3)],
        'Applicability, safety and replay guards precede action execution')
    fig,ax=plt.subplots(figsize=(6,3.4))
    n=result['summary']['n'];failures=result['summary']['failures']
    new_count=sum(r.get('new_exploratory',False) for r in result['predictions'])
    ax.bar(['Success','Failure','New valid CP'],[n-failures,failures,new_count],color=['#527bb5','#d37666','#888888'])
    ax.set_ylabel('Qualified primary checkpoints');ax.set_title(f'{n} observed Train CP; {new_count} new exploratory CP')
    save(fig,'data_distribution')
    fig,axes=plt.subplots(1,2,figsize=(10,3.8))
    for model in result['summary']['model_metrics']:
        rows=[r for r in result['predictions'] if r['p_failure'][model] is not None]
        y=np.array([r['y_failure'] for r in rows]);p=np.array([r['p_failure'][model] for r in rows])
        if len(set(y))<2:continue
        fpr,tpr,_=roc_curve(y,p);precision,recall,_=precision_recall_curve(y,p)
        axes[0].plot(fpr,tpr,label=model);axes[1].plot(recall,precision,label=model)
    axes[0].plot([0,1],[0,1],'k--',alpha=.5);axes[1].axhline(failures/n,color='k',linestyle='--',alpha=.5)
    axes[0].set(xlabel='False positive rate',ylabel='Failure recall',title='ROC: failure positive')
    axes[1].set(xlabel='Failure recall',ylabel='Failure precision',title='PR: failure positive')
    for ax in axes:ax.legend(fontsize=7);ax.set_xlim(0,1);ax.set_ylim(0,1.02)
    fig.suptitle('Historical Train template OOF only; shortcuts remain a limitation');save(fig,'roc_pr')
    fig,ax=plt.subplots(figsize=(5.5,4))
    for name,metric in result['summary']['model_metrics'].items():
        bins=[b for b in metric.get('calibration',[]) if b['n']]
        ax.plot([b['mean_predicted'] for b in bins],[b['observed_failure_rate'] for b in bins],marker='o',label=name)
    ax.plot([0,1],[0,1],'k--');ax.set(xlim=(0,1),ylim=(0,1),xlabel='Mean predicted failure',
        ylabel='Observed failure rate',title='OOF calibration: 5 fixed uniform bins');ax.legend(fontsize=7)
    save(fig,'calibration')
    fig,ax=plt.subplots(figsize=(6,3.4));x=np.arange(2)
    actions=['REPLAN','RETRY']
    rescue=[pairs['results'][a]['counts']['RESCUE'] for a in actions]
    harm=[pairs['results'][a]['counts']['HARM'] for a in actions]
    ax.bar(x-.18,rescue,.36,label='Rescue');ax.bar(x+.18,harm,.36,label='Harm')
    ax.set_xticks(x,actions);ax.set_ylabel('Observed checkpoint pairs');ax.set_ylim(0,max([1]+rescue+harm)+.1)
    count=pairs['results']['REPLAN']['paired_checkpoints']
    groups=pairs['results']['REPLAN']['template_clusters']
    ax.set_title(f'Observed REPLAN pairs: {count} CP / {groups} templates; exploratory only')
    ax.legend();save(fig,'rescue_harm')
    branches=batch.get('branches',[])
    fig,axes=plt.subplots(1,2,figsize=(9,3.5))
    names=[a for a in ('CONTINUE','REPLAN','RETRY') if any(r['action']==a for r in branches)]
    axes[0].bar(names,[np.mean([r['total_tokens'] for r in branches if r['action']==a and r.get('total_tokens') is not None]) for a in names])
    axes[0].set_ylabel('Mean joint tokens per observed branch')
    axes[1].bar(names,[np.mean([r['wall_latency_seconds'] for r in branches if r['action']==a]) for a in names])
    axes[1].set_ylabel('Mean branch wall seconds')
    cp_count=len({r['checkpoint_id'] for r in branches})
    fig.suptitle(f'Actual observed action costs: {cp_count} CP; no speedup claim');save(fig,'action_costs')
    fig,ax=plt.subplots(figsize=(8,3.5));names=list(policies['policy_summaries'])
    vals=[policies['policy_summaries'][n]['observed_success_rate'] for n in names]
    ax.bar(names,[0 if v is None else v for v in vals]);ax.set_ylim(0,1.08);ax.tick_params(axis='x',labelrotation=18)
    ax.set_ylabel('Success on observed support');ax.set_title('Policy replay: incomplete observations; no deployment/generalization claim')
    for i,n in enumerate(names):ax.text(i,1.02,f"n={policies['policy_summaries'][n]['observed_support']}",ha='center')
    save(fig,'policies')
    with (directory/'model_metrics.csv').open('x',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=['model','n','failures','auroc','auprc','brier_score','log_loss'],lineterminator='\n')
        writer.writeheader()
        for name,row in result['summary']['model_metrics'].items():writer.writerow({'model':name,**{k:row.get(k) for k in writer.fieldnames if k!='model'}})
    with (directory/'branch_costs.csv').open('x',newline='') as handle:
        names=['candidate_id','action','y','model_requests','prompt_tokens','completion_tokens','total_tokens','tool_calls','wall_latency_seconds']
        writer=csv.DictWriter(handle,fieldnames=names,lineterminator='\n');writer.writeheader()
        for r in branches:writer.writerow({k:r.get(k) for k in names})
