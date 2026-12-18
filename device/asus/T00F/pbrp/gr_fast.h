#ifndef GR_FAST_H
#define GR_FAST_H

void gr_fast_set_target(void* draw);
void gr_fast_set_color(unsigned char r, unsigned char g, unsigned char b, unsigned char a);
void gr_fast_set_clip(int x, int y, int w, int h);
void gr_fast_reset_clip(int w, int h);
int gr_fast_fill(int x, int y, int w, int h);
int gr_fast_blit(void* source, int sx, int sy, int w, int h, int dx, int dy);
int gr_ttf_blit_a8_fast(const void* surface, int x, int y, int max_height);

#endif
