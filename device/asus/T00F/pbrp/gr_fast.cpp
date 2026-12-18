// Fast paths for PBRP/Recovery software rendering on Atom Z2560 (SSSE3, no SSE4).
// The normal pixelflinger generic scanline path is very slow on x86; these
// helpers cover the hot operations used by the UI: solid fills, RGBA PNG
// blits (with SRC_ALPHA / ONE_MINUS_SRC_ALPHA blending) and A8 text masks.
// All pixel output is kept byte-for-byte equivalent to the generic path
// under RECOVERY_BGRA, where the pre-flip draw buffer is stored in logical
// R,G,B,A byte order and fbdev_flip() converts it to the panel's B,G,R,A.

#include <stdint.h>
#include <string.h>
#include <algorithm>
#include <linux/types.h>

#include <pixelflinger/pixelflinger.h>
#include "minuitwrp/minui.h"
#include "gr_fast.h"

#if defined(RECOVERY_BGRA) && defined(__SSE2__) && defined(__SSSE3__)
#include <emmintrin.h>
#include <tmmintrin.h>
#define GR_FAST_SIMD 1
#else
#define GR_FAST_SIMD 0
#endif

extern unsigned int gr_rotation;

static GRSurface* fast_draw = NULL;
static unsigned char fast_r = 255, fast_g = 255, fast_b = 255, fast_a = 255;
static int fast_clip_x0 = 0, fast_clip_y0 = 0, fast_clip_x1 = 0, fast_clip_y1 = 0;

void gr_fast_set_target(void* draw) {
    fast_draw = (GRSurface*)draw;
}

void gr_fast_set_color(unsigned char r, unsigned char g, unsigned char b, unsigned char a) {
    fast_r = r;
    fast_g = g;
    fast_b = b;
    fast_a = a;
}

void gr_fast_set_clip(int x, int y, int w, int h) {
    fast_clip_x0 = x;
    fast_clip_y0 = y;
    fast_clip_x1 = x + w;
    fast_clip_y1 = y + h;
}

void gr_fast_reset_clip(int w, int h) {
    fast_clip_x0 = 0;
    fast_clip_y0 = 0;
    fast_clip_x1 = w;
    fast_clip_y1 = h;
}

#if GR_FAST_SIMD
static inline bool fast_can_draw() {
    return fast_draw && gr_rotation == 0 && fast_draw->pixel_bytes == 4 &&
           fast_draw->data && fast_draw->format == GGL_PIXEL_FORMAT_BGRA_8888 &&
           fast_draw->row_bytes > 0;
}

static inline unsigned char fast_div255(unsigned int x) {
    x += 128;
    x += x >> 8;
    return (unsigned char)(x >> 8);
}

static inline __m128i fast_blend4(__m128i srcBytes, __m128i alphaBytes, const uint8_t* dstPtr) {
    const __m128i zero = _mm_setzero_si128();
    const __m128i c255 = _mm_set1_epi16(255);
    const __m128i c128 = _mm_set1_epi16(128);

    __m128i aLo = _mm_unpacklo_epi8(alphaBytes, zero);
    __m128i aHi = _mm_unpackhi_epi8(alphaBytes, zero);
    __m128i sLo = _mm_unpacklo_epi8(srcBytes, zero);
    __m128i sHi = _mm_unpackhi_epi8(srcBytes, zero);
    __m128i d = _mm_loadu_si128(reinterpret_cast<const __m128i*>(dstPtr));
    __m128i dLo = _mm_unpacklo_epi8(d, zero);
    __m128i dHi = _mm_unpackhi_epi8(d, zero);

    __m128i invLo = _mm_sub_epi16(c255, aLo);
    __m128i invHi = _mm_sub_epi16(c255, aHi);

    __m128i sumLo = _mm_add_epi16(_mm_mullo_epi16(sLo, aLo), _mm_mullo_epi16(dLo, invLo));
    __m128i sumHi = _mm_add_epi16(_mm_mullo_epi16(sHi, aHi), _mm_mullo_epi16(dHi, invHi));

    __m128i tLo = _mm_add_epi16(sumLo, c128);
    __m128i tHi = _mm_add_epi16(sumHi, c128);
    tLo = _mm_srli_epi16(_mm_add_epi16(tLo, _mm_srli_epi16(tLo, 8)), 8);
    tHi = _mm_srli_epi16(_mm_add_epi16(tHi, _mm_srli_epi16(tHi, 8)), 8);

    __m128i res = _mm_packus_epi16(tLo, tHi);
    // Destination alpha is not displayed; keep it opaque like the other layers.
    return _mm_or_si128(res, _mm_set1_epi32(0xFF000000));
}
#endif

int gr_fast_fill(int x, int y, int w, int h) {
#if GR_FAST_SIMD
    if (!fast_can_draw())
        return 0;
    if (w <= 0 || h <= 0 || fast_a == 0)
        return 1;

    int x0 = std::max(std::max(x, fast_clip_x0), 0);
    int y0 = std::max(std::max(y, fast_clip_y0), 0);
    int x1 = std::min(std::min(x + w, fast_clip_x1), fast_draw->width);
    int y1 = std::min(std::min(y + h, fast_clip_y1), fast_draw->height);
    if (x0 >= x1 || y0 >= y1)
        return 1;

    const unsigned char r = fast_r, g = fast_g, b = fast_b, a = fast_a;
    const uint32_t px = (uint32_t)r | ((uint32_t)g << 8) | ((uint32_t)b << 16) | ((uint32_t)a << 24);
    const __m128i vpx = _mm_set1_epi32((int)px);

    for (int yy = y0; yy < y1; ++yy) {
        uint8_t* row = fast_draw->data + (size_t)yy * fast_draw->row_bytes + (size_t)x0 * 4;
        int n = x1 - x0;
        if (a == 255) {
            while (n >= 4) {
                _mm_storeu_si128(reinterpret_cast<__m128i*>(row), vpx);
                row += 16;
                n -= 4;
            }
            for (int i = 0; i < n; ++i) {
                *row++ = r;
                *row++ = g;
                *row++ = b;
                *row++ = a;
            }
        } else {
            const __m128i alphaBytes = _mm_set1_epi8((char)a);
            while (n >= 4) {
                __m128i res = fast_blend4(vpx, alphaBytes, row);
                _mm_storeu_si128(reinterpret_cast<__m128i*>(row), res);
                row += 16;
                n -= 4;
            }
            for (int i = 0; i < n; ++i) {
                unsigned char inv = 255 - a;
                row[0] = fast_div255((unsigned int)r * a + (unsigned int)row[0] * inv);
                row[1] = fast_div255((unsigned int)g * a + (unsigned int)row[1] * inv);
                row[2] = fast_div255((unsigned int)b * a + (unsigned int)row[2] * inv);
                row[3] = 255;
                row += 4;
            }
        }
    }
    return 1;
#else
    (void)x; (void)y; (void)w; (void)h;
    return 0;
#endif
}

int gr_fast_blit(void* source, int sx, int sy, int w, int h, int dx, int dy) {
#if GR_FAST_SIMD
    if (!fast_can_draw())
        return 0;
    const GGLSurface* src = (const GGLSurface*)source;
    if (!src || src->format != GGL_PIXEL_FORMAT_RGBA_8888 || !src->data ||
        w <= 0 || h <= 0)
        return 0;
    const int srcStride = (int)src->stride;
    const int srcW = (int)src->width;
    const int srcH = (int)src->height;
    if (srcStride <= 0 || srcW <= 0 || srcH <= 0)
        return 0;

    int x0 = std::max(std::max(dx, fast_clip_x0), 0);
    int y0 = std::max(std::max(dy, fast_clip_y0), 0);
    int x1 = std::min(std::min(dx + w, fast_clip_x1), fast_draw->width);
    int y1 = std::min(std::min(dy + h, fast_clip_y1), fast_draw->height);

    int srcX = sx + (x0 - dx);
    int srcY = sy + (y0 - dy);
    int n = x1 - x0;
    int rows = y1 - y0;

    if (srcX < 0) {
        x0 -= srcX;
        n += srcX;
        srcX = 0;
    }
    if (srcY < 0) {
        y0 -= srcY;
        rows += srcY;
        srcY = 0;
    }
    if (n > 0 && srcX + n > srcW)
        n = srcW - srcX;
    if (rows > 0 && srcY + rows > srcH)
        rows = srcH - srcY;
    if (n <= 0 || rows <= 0)
        return 1;

    const __m128i swapMask = _mm_setr_epi8(2,1,0,3, 6,5,4,7, 10,9,8,11, 14,13,12,15);
    const __m128i alphaMask = _mm_setr_epi8(3,3,3,3, 7,7,7,7, 11,11,11,11, 15,15,15,15);

    for (int yy = 0; yy < rows; ++yy) {
        const uint8_t* srcRow = src->data + ((size_t)(srcY + yy) * (size_t)srcStride + (size_t)srcX) * 4;
        uint8_t* dstRow = fast_draw->data + (size_t)(y0 + yy) * fast_draw->row_bytes + (size_t)x0 * 4;
        int rem = n;
        while (rem >= 4) {
            __m128i raw = _mm_loadu_si128(reinterpret_cast<const __m128i*>(srcRow));
            __m128i sw = _mm_shuffle_epi8(raw, swapMask);
            __m128i ab = _mm_shuffle_epi8(sw, alphaMask);
            __m128i res = fast_blend4(sw, ab, dstRow);
            _mm_storeu_si128(reinterpret_cast<__m128i*>(dstRow), res);
            srcRow += 16;
            dstRow += 16;
            rem -= 4;
        }
        for (int i = 0; i < rem; ++i) {
            // PNG loader applies png_set_bgr() under RECOVERY_BGRA: raw bytes are B,G,R,A.
            unsigned char b = srcRow[0];
            unsigned char g = srcRow[1];
            unsigned char r = srcRow[2];
            unsigned char a = srcRow[3];
            unsigned char inv = 255 - a;
            dstRow[0] = fast_div255((unsigned int)r * a + (unsigned int)dstRow[0] * inv);
            dstRow[1] = fast_div255((unsigned int)g * a + (unsigned int)dstRow[1] * inv);
            dstRow[2] = fast_div255((unsigned int)b * a + (unsigned int)dstRow[2] * inv);
            dstRow[3] = 255;
            srcRow += 4;
            dstRow += 4;
        }
    }
    return 1;
#else
    (void)source; (void)sx; (void)sy; (void)w; (void)h; (void)dx; (void)dy;
    return 0;
#endif
}

int gr_ttf_blit_a8_fast(const void* surface, int x, int y, int max_height) {
#if GR_FAST_SIMD
    if (!fast_can_draw())
        return 0;
    const GGLSurface* src = (const GGLSurface*)surface;
    if (!src || src->format != GGL_PIXEL_FORMAT_A_8 || !src->data)
        return 0;
    const int srcStride = (int)src->stride;
    const int srcW = (int)src->width;
    int height = (int)src->height;
    if (srcStride <= 0 || srcW <= 0)
        return 0;
    if (max_height >= 0 && max_height < height)
        height = max_height;
    if (height <= 0)
        return 1;

    int x0 = std::max(std::max(x, fast_clip_x0), 0);
    int y0 = std::max(std::max(y, fast_clip_y0), 0);
    int x1 = std::min(std::min(x + srcW, fast_clip_x1), fast_draw->width);
    int y1 = std::min(std::min(y + height, fast_clip_y1), fast_draw->height);
    if (x0 >= x1 || y0 >= y1)
        return 1;

    int srcX = x0 - x;
    uint32_t px = (uint32_t)fast_r | ((uint32_t)fast_g << 8) | ((uint32_t)fast_b << 16) | 0xFF000000u;
    const __m128i color = _mm_set1_epi32((int)px);
    const __m128i alphaMask = _mm_setr_epi8(0,0,0,0, 1,1,1,1, 2,2,2,2, 3,3,3,3);

    for (int yy = y0; yy < y1; ++yy) {
        const uint8_t* srcRow = src->data + (size_t)(yy - y) * (size_t)srcStride + srcX;
        uint8_t* dstRow = fast_draw->data + (size_t)yy * fast_draw->row_bytes + (size_t)x0 * 4;
        int rem = x1 - x0;
        while (rem >= 4) {
            uint32_t a4bits;
            memcpy(&a4bits, srcRow, 4);
            __m128i a4 = _mm_cvtsi32_si128((int)a4bits);
            __m128i ab = _mm_shuffle_epi8(a4, alphaMask);
            __m128i res = fast_blend4(color, ab, dstRow);
            _mm_storeu_si128(reinterpret_cast<__m128i*>(dstRow), res);
            srcRow += 4;
            dstRow += 16;
            rem -= 4;
        }
        for (int i = 0; i < rem; ++i) {
            unsigned int a = srcRow[i];
            if (a != 0) {
                unsigned char inv = 255 - a;
                dstRow[0] = fast_div255((unsigned int)fast_r * a + (unsigned int)dstRow[0] * inv);
                dstRow[1] = fast_div255((unsigned int)fast_g * a + (unsigned int)dstRow[1] * inv);
                dstRow[2] = fast_div255((unsigned int)fast_b * a + (unsigned int)dstRow[2] * inv);
                dstRow[3] = 255;
            }
            dstRow += 4;
        }
    }
    return 1;
#else
    (void)surface; (void)x; (void)y; (void)max_height;
    return 0;
#endif
}
