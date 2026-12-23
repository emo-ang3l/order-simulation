import csv
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

root = Path(__file__).resolve().parents[1]
data = root / 'результаты'
dest = root / 'рисунки'
styles = [('sync','Прямые вызовы','black','o','-'),('broker','Брокер','0.43','s','--')]


def draw():
    dest.mkdir(exist_ok=True)
    stats = json.loads((data/'summary.json').read_text(encoding='utf8'))
    plt.rcParams.update({'font.size':11,'axes.spines.right':False,'axes.spines.top':False})

    def save(fig,i):
        for ax in fig.axes:
            ax.grid(axis='y',color='.87',linewidth=.6)
            ax.set_axisbelow(True)
            ax.set_ylim(bottom=0)
        fig.tight_layout()
        for ext in ['png','pdf']:
            fig.savefig(dest/f'fig{i}.{ext}',dpi=240)
        plt.close(fig)

    fig,axes = plt.subplots(1,3,figsize=(10,4))
    metrics = [('loss','Доля отказов, %'),('response_p95','Ответ p95, с'),('completion_p95','Выполнение p95, с'),('q1','Очередь оплаты, заказов')]
    for ax,(key,title) in zip(axes,metrics):
        for j,(arch,label,col,_,_) in enumerate(styles):
            y,err = zip(*(stats[f'main_{s}_{arch}'][key] for s in 'ABC'))
            ax.bar([x+.36*j for x in range(3)],y,.34,yerr=err,capsize=3,label=label,
                   color=['.25','.88'][j],edgecolor='black',hatch=['','///'][j])
        ax.set_xticks([.18,1.18,2.18],list('ABC'))
        ax.set_title(title)
    axes[0].legend(loc='upper left',fontsize=9)
    axes[0].set_ylim(top=13)
    save(fig,3)
    for i,scenario in enumerate('BC',4):
        fig,axes = plt.subplots(2,1,figsize=(9,5.1),sharex=True)
        for ax,key,title in zip(axes,['queue','rejected'],['Ожидает оплаты, ед.','Отказов с начала\nнаблюдения, ед.']):
            ax.axvspan(240,360,color='.91')
            for arch,label,col,marker,line in styles:
                with (data/f'trace_{scenario}_{arch}.csv').open(encoding='utf-8-sig') as f:
                    rows = list(csv.DictReader(f))
                ax.plot([int(r['time']) for r in rows],[int(r[key]) for r in rows],
                        color=col,ls=line,marker=marker,markevery=45,ms=3,label=label,lw=1.3)
            ax.set_ylabel(title)
            ax.set_xlim(120,720)
        axes[0].legend()
        axes[1].set_xlabel('Модельное время, с')
        save(fig,i)
    fig,axes = plt.subplots(2,2,figsize=(10,6))
    for ax,(key,title) in zip(axes.flat,metrics):
        xs = [6,9,12,14,16,18,20]
        for arch,label,col,marker,line in styles:
            ax.plot(xs,[stats[f'rate_{v}_{arch}'][key][0] for v in xs],ls=line,
                    color=col,marker=marker,label=label,ms=5,fillstyle='none' if arch=='broker' else 'full')
        ax.axvline(15,color='.6',ls=':')
        ax.set_title(title)
        ax.set_xlabel('Интенсивность, заказов/с')
        ax.set_xticks(xs)
    axes[0,0].legend()
    save(fig,6)
    fig,axes = plt.subplots(2,2,figsize=(10,6))
    for j,(series,xs,arch,xlabel) in enumerate([('timeout',[.5,1,2,4],'sync','Таймаут, с'),('capacity',[50,150,300,600,1000],'broker','Ёмкость очереди, сообщений')]):
        for i,(key,title) in enumerate([metrics[0],metrics[2]]):
            ax = axes[i,j]
            ys,errs = zip(*(stats[f'{series}_{x}_{arch}'][key] for x in xs))
            ax.errorbar(xs,ys,yerr=errs,fmt='ko-',capsize=4)
            ax.set_xticks(xs)
            ax.set_xlabel(xlabel)
            ax.set_ylabel(title)
            if not i:
                ax.set_title(styles[j][1])
    save(fig,7)


if __name__ == '__main__':
    draw()

