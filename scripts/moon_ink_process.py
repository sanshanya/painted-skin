"""Show the actual chapter outputs in the changed branches."""
from moon_patch_review import *
from moon_ink_refit import OUT
def main():
    meta,events=load('R69')
    plan=json.loads((OUT/'plan.json').read_text())
    final,m=compile_plan(events,meta,plan,'Moon_R70')
    crops={'pin':(1030,1102,1202,1220),'locks':(860,638,1048,800),'ribbon':(649,928,811,1056)}
    rect=(649,638,1202,1220)
    for version,score,doc in [('R69',events,meta),('R70',final,m)]:
        stages=['09','13','14','16']
        stops=[n for n,c in zip(doc['end_event_counts'],doc['chapters']) if c['stage'][:2] in stages]
        frames=replay(score,rect,stops,absolute=True)
        for key,(x,y,r,b) in crops.items():
            compare_sheet([(f'{version} · 第 {k} 阶段',pic.crop((x-rect[0],y-rect[1],r-rect[0],b-rect[1]))) for k,pic in zip(stages,frames)],2,OUT/(key+'_'+version+'_stages.png'))
        full=Image.open(ROOT/f'runs/Moon_{version}/final.png').convert('RGB')
        print(version,'max deviation',np.abs(np.float32(frames[-1])-np.float32(full.crop(rect))).max())
if __name__=='__main__':main()
