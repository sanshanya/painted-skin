"""Review sheets for the chapter and final composites."""
from measure_moon_layers import OUT, Image, ImageDraw, ImageFont, image, ref, src
from moon_timeline import Canvas, load
def sheet(file,labels,boxes,w):
    gap=16
    heights=[round(w*(b[3]-b[1])/(b[2]-b[0])) for b in boxes]
    out=Image.new('RGB',((w+gap)*len(labels)+gap,sum(heights)+gap*len(boxes)+66),'#101929')
    draw=ImageDraw.Draw(out)
    font='/System/Library/Fonts/Hiragino Sans GB.ttc'
    for col,(label,sub,im) in enumerate(labels):
        x=gap+col*(gap+w)
        draw.text((x,6),label,font=ImageFont.truetype(font,21),fill='#def0ff')
        draw.text((x,35),sub,font=ImageFont.truetype(font,16),fill='#82d9d0')
        y=66
        for box,h in zip(boxes,heights):
            out.paste(im.crop(box).resize((w,h),Image.Resampling.LANCZOS),(x,y))
            y+=h+gap
    out.save(OUT/file)
if __name__=='__main__':
    chosen=image('28')
    old=image('21')
    comparison=[('原画','同一位置对照',ref),('R21','原始版本  ·  3,344 笔',old),('R28','回修和精简后  ·  2,751 笔',chosen)]
    sheet('comparison.png',comparison,[(0,0,1727,2428)],450)
    cuts=[(444,420,1024,724),(714,1865,1164,2165),(1216,82,1716,467)]
    sheet('details.png',comparison,cuts,445)
    sheet('stack.png',[('R21','修正留到第十二阶段',old),('R22','提前并下移到手臂和衣料层',image('22_under')),
                       ('R28','提前并保留独立修正层',chosen)],[(707,1840,1127,2250),(273,1320,573,1610)],390)
    events,meta=load()
    with Canvas(1727,2428,meta['viewport_xywh'][:2]) as canvas:
        canvas.apply_events(events[:meta['end_event_counts'][5]])
        original=Image.fromarray(canvas.composite())
        original.save(OUT/'R21_stage06.png')
    sheet('early.png',[('第六阶段 · 原版','前臂和袖口尚待后期补笔',original),
                      ('第六阶段 · 回修后','修正移入手臂定形阶段',Image.open(src('28')/'stage_06.png')),
                      ('R28 · 完整重放','后续图层与反光已接回',chosen)],[(707,1840,1127,2250),(273,1320,573,1610)],390)
