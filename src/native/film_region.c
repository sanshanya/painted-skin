// Optional region compositor for normal, unclipped libmypaint painting replays.
#include "paint_adapter.c"

void film_region(FixedTiledMirror **layers, float *opacity, int n,
                 int x, int y, int w, int h, uint8_t *rgb) {
    const int width=layers[0]->width, height=layers[0]->height;
    int x1=x+w<width?x+w:width, y1=y+h<height?y+h:height;
    for(int j=y<0?0:y;j<y1;j++){
        for(int i=x<0?0:x;i<x1;i++){
            float t=1,r=0,g=0,b=0;
            for(int k=n-1;k>=0 && t>0.00001f;k--){
                uint16_t *p=pixel_at(layers[k],i,j);
                if(!p[3])continue;
                float a=(int)(p[3]*(255.f/32768.f)+.5f)*opacity[k]/255.f;
                float f=255.f/p[3];
                r+=t*a*(int)(p[0]*f+.5f);
                g+=t*a*(int)(p[1]*f+.5f);
                b+=t*a*(int)(p[2]*f+.5f);
                t*=1-a;
            }
            uint8_t *out=rgb+3*((size_t)j*width+i);
            out[0]=(uint8_t)fminf(255,r+t*250+.5f);
            out[1]=(uint8_t)fminf(255,g+t*250+.5f);
            out[2]=(uint8_t)fminf(255,b+t*247+.5f);
        }
    }
}
