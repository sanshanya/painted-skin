from moon_eye_fit import *
def run():
    es,m=stream(40)
    ops=revised()
    merged={}
    final=[]
    for op in ops:
        if op['op']=='patch':
            if op['id'] not in merged:
                merged[op['id']]=patch(op['id'])
                final.append(merged[op['id']])
            merged[op['id']]['values'].update(op['values'])
        else:final.append(op)
    assert draft(es,m,ops)==draft(es,m,final)
    (OUT/'refine.json').write_text(json.dumps(final,ensure_ascii=False,indent=1))
    ims=inspect(es,m,final)
    study('candidate',[('原画',original()),('R39',exported(39)),('05',ims[0]),('调后',ims[1])],scale=2)
    for x,y,u,v in [(449,518,977,627),(430,520,520,630),(520,520,550,630),(550,540,655,610),(804,548,942,620),(942,515,985,629),(480,600,540,665),(890,510,950,565)]:
        print(x,y,u,v,*[round(float(abs(np.float32(t)-np.float32(original()))[y-480:v-480,x-420:u-420].mean()),2) for t in [exported(39),*ims]])
if __name__=='__main__':run()
