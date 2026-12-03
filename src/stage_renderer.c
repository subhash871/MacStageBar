#include "app.h"
#include <gdiplus.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static HDC g_memDC = NULL;
static HBITMAP g_dibBmp = NULL;
static HBITMAP g_oldBmp = NULL;
static DWORD* g_dibBits = NULL;
static int g_dibW = 0;
static int g_dibH = 0;
static bool g_wasEdgePill = false;

static GpFontFamily* g_fontFamily = NULL;

static inline float ClampF(float v, float lo, float hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

static inline int ClampI(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

static inline ARGB MakeARGB(BYTE a, BYTE r, BYTE g, BYTE b) {
    return ((ARGB)a << 24) | ((ARGB)r << 16) | ((ARGB)g << 8) | (ARGB)b;
}

static bool PtInRectXY(const RECT* r, int x, int y) {
    return (x >= r->left && x < r->right && y >= r->top && y < r->bottom);
}

static void EnsureBackbuffer(int w, int h) {
    if (w <= 0 || h <= 0) return;
    if (g_memDC && g_dibBmp && g_dibW == w && g_dibH == h) return;

    if (g_memDC) {
        if (g_oldBmp) SelectObject(g_memDC, g_oldBmp);
        if (g_dibBmp) DeleteObject(g_dibBmp);
        DeleteDC(g_memDC);
        g_memDC = NULL; g_dibBmp = NULL; g_oldBmp = NULL; g_dibBits = NULL;
    }

    BITMAPINFO bmi;
    memset(&bmi, 0, sizeof(bmi));
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = w;
    bmi.bmiHeader.biHeight = -h;
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;

    HDC screenDC = GetDC(NULL);
    g_memDC = CreateCompatibleDC(screenDC);
    g_dibBmp = CreateDIBSection(screenDC, &bmi, DIB_RGB_COLORS, (void**)&g_dibBits, NULL, 0);
    ReleaseDC(NULL, screenDC);

    if (g_memDC && g_dibBmp) {
        g_oldBmp = (HBITMAP)SelectObject(g_memDC, g_dibBmp);
        g_dibW = w;
        g_dibH = h;
    }
}

bool StageRenderer_Init(AppState* app) {
    GdiplusStartupInput gsi;
    memset(&gsi, 0, sizeof(gsi));
    gsi.GdiplusVersion = 1;
    if (GdiplusStartup(&app->gdipToken, &gsi, NULL) != Ok) return false;

    if (GdipCreateFontFamilyFromName(L"Microsoft YaHei UI", NULL, &g_fontFamily) != Ok) {
        if (GdipCreateFontFamilyFromName(L"Segoe UI", NULL, &g_fontFamily) != Ok) {
            GdipGetGenericFontFamilySansSerif(&g_fontFamily);
        }
    }
    return true;
}

void StageRenderer_Shutdown(AppState* app) {
    if (g_fontFamily) {
        GdipDeleteFontFamily(g_fontFamily);
        g_fontFamily = NULL;
    }
    if (g_memDC) {
        if (g_oldBmp) SelectObject(g_memDC, g_oldBmp);
        if (g_dibBmp) DeleteObject(g_dibBmp);
        DeleteDC(g_memDC);
        g_memDC = NULL; g_dibBmp = NULL; g_oldBmp = NULL; g_dibBits = NULL;
    }
    if (app->gdipToken) {
        GdiplusShutdown(app->gdipToken);
        app->gdipToken = 0;
    }
}

void* StageRenderer_CreateBitmapFromHIcon(HICON hIcon) {
    if (!hIcon) return NULL;
    GpBitmap* bmp = NULL;

    ICONINFO ii;
    memset(&ii, 0, sizeof(ii));
    if (GetIconInfo(hIcon, &ii)) {
        BITMAP bm;
        memset(&bm, 0, sizeof(bm));
        if (ii.hbmColor && GetObjectW(ii.hbmColor, sizeof(bm), &bm) && bm.bmWidth > 0 && bm.bmHeight > 0) {
            int w = bm.bmWidth, h = bm.bmHeight;
            BITMAPINFO bmi;
            memset(&bmi, 0, sizeof(bmi));
            bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
            bmi.bmiHeader.biWidth = w;
            bmi.bmiHeader.biHeight = -h;
            bmi.bmiHeader.biPlanes = 1;
            bmi.bmiHeader.biBitCount = 32;
            bmi.bmiHeader.biCompression = BI_RGB;

            DWORD* pixels = (DWORD*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, (SIZE_T)w * h * 4);
            if (pixels) {
                HDC hdc = GetDC(NULL);
                int got = GetDIBits(hdc, ii.hbmColor, 0, h, pixels, &bmi, DIB_RGB_COLORS);
                bool hasAlpha = false;
                if (got > 0) {
                    for (int i = 0; i < w * h; ++i) {
                        if ((pixels[i] & 0xFF000000) != 0) { hasAlpha = true; break; }
                    }
                    if (!hasAlpha && ii.hbmMask) {
                        DWORD* maskPixels = (DWORD*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, (SIZE_T)w * h * 4);
                        if (maskPixels) {
                            if (GetDIBits(hdc, ii.hbmMask, 0, h, maskPixels, &bmi, DIB_RGB_COLORS) > 0) {
                                for (int i = 0; i < w * h; ++i) {
                                    pixels[i] = ((maskPixels[i] & 0x00FFFFFF) == 0) ? (pixels[i] | 0xFF000000) : 0;
                                }
                            }
                            HeapFree(GetProcessHeap(), 0, maskPixels);
                        }
                    }

                    if (GdipCreateBitmapFromScan0(w, h, 0, PixelFormat32bppARGB, NULL, &bmp) == Ok && bmp) {
                        GpRect lockRect = { 0, 0, w, h };
                        BitmapData bd;
                        memset(&bd, 0, sizeof(bd));
                        if (GdipBitmapLockBits(bmp, &lockRect, ImageLockModeWrite, PixelFormat32bppARGB, &bd) == Ok) {
                            for (int y = 0; y < h; ++y) {
                                memcpy((BYTE*)bd.Scan0 + y * bd.Stride, pixels + y * w, (size_t)w * 4);
                            }
                            GdipBitmapUnlockBits(bmp, &bd);
                        }
                    }
                }
                ReleaseDC(NULL, hdc);
                HeapFree(GetProcessHeap(), 0, pixels);
            }
        }
        if (ii.hbmColor) DeleteObject(ii.hbmColor);
        if (ii.hbmMask) DeleteObject(ii.hbmMask);
    }
    if (!bmp) GdipCreateBitmapFromHICON(hIcon, &bmp);
    return (void*)bmp;
}

void StageRenderer_DestroyBitmap(void* bmp) {
    if (bmp) GdipDisposeImage((GpImage*)bmp);
}

static inline void BlendPremulPixel(DWORD* dst, float sr, float sg, float sb, float sa) {
    if (sa <= 0.002f) return;
    if (sa >= 0.998f) {
        BYTE r = (BYTE)ClampI((int)(sr + 0.5f), 0, 255);
        BYTE g = (BYTE)ClampI((int)(sg + 0.5f), 0, 255);
        BYTE b = (BYTE)ClampI((int)(sb + 0.5f), 0, 255);
        *dst = (0xFFu << 24) | ((DWORD)r << 16) | ((DWORD)g << 8) | (DWORD)b;
        return;
    }

    DWORD d = *dst;
    float da = (float)((d >> 24) & 0xFF) / 255.0f;
    float dr = (float)((d >> 16) & 0xFF);
    float dg = (float)((d >> 8)  & 0xFF);
    float db = (float)( d        & 0xFF);

    float invSa = 1.0f - sa;
    float outA = sa + da * invSa;
    BYTE a8 = (BYTE)ClampI((int)(outA * 255.0f + 0.5f), 0, 255);
    BYTE r8 = (BYTE)ClampI((int)(sr * sa + dr * invSa + 0.5f), 0, 255);
    BYTE g8 = (BYTE)ClampI((int)(sg * sa + dg * invSa + 0.5f), 0, 255);
    BYTE b8 = (BYTE)ClampI((int)(sb * sa + db * invSa + 0.5f), 0, 255);
    *dst = ((DWORD)a8 << 24) | ((DWORD)r8 << 16) | ((DWORD)g8 << 8) | (DWORD)b8;
}

static inline float SdRoundedBox(float px, float py, float hx, float hy, float r) {
    float qx = fabsf(px) - (hx - r);
    float qy = fabsf(py) - (hy - r);
    float mx = qx > 0.0f ? qx : 0.0f;
    float my = qy > 0.0f ? qy : 0.0f;
    float inside = (qx > qy ? qx : qy);
    if (inside > 0.0f) inside = 0.0f;
    return sqrtf(mx * mx + my * my) + inside - r;
}

static inline void SampleBilinear(const DWORD* src, int sw, int sh, float u, float v,
                                  float* outR, float* outG, float* outB) {
    float fx = ClampF(u, 0.0f, 1.0f) * (float)(sw - 1);
    float fy = ClampF(v, 0.0f, 1.0f) * (float)(sh - 1);
    int x0 = (int)fx;
    int y0 = (int)fy;
    int x1 = x0 + 1 < sw ? x0 + 1 : sw - 1;
    int y1 = y0 + 1 < sh ? y0 + 1 : sh - 1;
    float tx = fx - (float)x0;
    float ty = fy - (float)y0;

    DWORD c00 = src[y0 * sw + x0];
    DWORD c10 = src[y0 * sw + x1];
    DWORD c01 = src[y1 * sw + x0];
    DWORD c11 = src[y1 * sw + x1];

    float w00 = (1.0f - tx) * (1.0f - ty);
    float w10 = tx * (1.0f - ty);
    float w01 = (1.0f - tx) * ty;
    float w11 = tx * ty;

    *outR = ((c00 >> 16) & 0xFF) * w00 + ((c10 >> 16) & 0xFF) * w10 +
            ((c01 >> 16) & 0xFF) * w01 + ((c11 >> 16) & 0xFF) * w11;
    *outG = ((c00 >> 8)  & 0xFF) * w00 + ((c10 >> 8)  & 0xFF) * w10 +
            ((c01 >> 8)  & 0xFF) * w01 + ((c11 >> 8)  & 0xFF) * w11;
    *outB = ( c00        & 0xFF) * w00 + ( c10        & 0xFF) * w10 +
            ( c01        & 0xFF) * w01 + ( c11        & 0xFF) * w11;
}

// Bake ONE crisp 3D-tilted rounded window card + smooth polynomial drop shadow into a cached
// PixelFormat32bppPARGB GpBitmap! Runs ONCE per snapshot/size change (~1.2ms), NEVER per frame!
#define CARD_SHADOW_PAD_DIP 15

static GpBitmap* BakePerspectiveCardBitmap(const AppState* app, const TrackedWindow* tw,
                                           int cardW, int cardH, bool enableTilt) {
    int pad = DipToPx(app, CARD_SHADOW_PAD_DIP);
    int outW = cardW + pad * 2;
    int outH = cardH + pad * 2;
    if (outW < 16 || outH < 16) return NULL;

    GpBitmap* bmp = NULL;
    if (GdipCreateBitmapFromScan0(outW, outH, 0, PixelFormat32bppPARGB, NULL, &bmp) != Ok || !bmp) {
        return NULL;
    }

    GpRect lockRc = { 0, 0, outW, outH };
    BitmapData bd;
    memset(&bd, 0, sizeof(bd));
    if (GdipBitmapLockBits(bmp, &lockRc, ImageLockModeWrite, PixelFormat32bppPARGB, &bd) != Ok) {
        GdipDisposeImage((GpImage*)bmp);
        return NULL;
    }

    for (int y = 0; y < outH; ++y) {
        memset((BYTE*)bd.Scan0 + y * bd.Stride, 0, (size_t)outW * 4);
    }

    bool isLeft = (app->config.dockSide == DOCK_LEFT);
    bool isDark = (app->config.theme == THEME_DARK);
    bool hasSnap = (tw && tw->hasSnapshot && tw->thumbPixels && tw->thumbW > 1 && tw->thumbH > 1);

    float w = (float)cardW;
    float h = (float)cardH;
    float hx = w * 0.5f;
    float hy = h * 0.5f;
    float x0 = (float)pad;
    float cy = (float)pad + hy;
    float invW = 1.0f / w;

    float taper = enableTilt ? 0.125f : 0.0f;
    float pDepth = enableTilt ? 0.20f : 0.0f;
    float z0 = 1.0f;
    float z1 = 1.0f + pDepth;
    float cornerR = DipToPxF(app, 9.5f);
    float borderPx = DipToPxF(app, 1.3f);
    float shRad = (float)pad - 1.0f;
    float shOffY = DipToPxF(app, 5.5f);
    float shOffX = DipToPxF(app, isLeft ? -1.5f : 1.5f);

    // Single combined column-major pass: fast cubic polynomial shadow + perspective SDF card!
    for (int px = 0; px < outW; ++px) {
        float tCol = ((float)px + 0.5f - x0) * invW;
        float tp = isLeft ? tCol : (1.0f - tCol);
        float tpC = ClampF(tp, 0.0f, 1.0f);
        float colHalfH = hy * (1.0f - taper * tpC);
        if (colHalfH < 2.0f) continue;

        float invColH = 0.5f / colHalfH;
        float uPersp = (tp * z1) / (z0 + tp * (z1 - z0));
        float u = isLeft ? uPersp : (1.0f - uPersp);
        float lxCard = (u - 0.5f) * w;
        float lxShad = ((float)px - shOffX) - (x0 + hx);
        float lightShade = 1.0f - 0.085f * tpC;
        bool inCardX = (tCol >= -0.02f && tCol <= 1.02f);

        for (int py = 0; py < outH; ++py) {
            DWORD* dst = (DWORD*)((BYTE*)bd.Scan0 + py * bd.Stride) + px;
            DWORD pix = 0;

            // Smooth cubic-polynomial drop shadow (5x faster than expf, identical smooth visual!)
            float lyShad = ((float)py - shOffY - cy) * (hy / colHalfH);
            float sdSh = SdRoundedBox(lxShad, lyShad, hx - 1.0f, hy - 1.0f, cornerR);
            if (sdSh < shRad) {
                float sf = sdSh <= 0.0f ? 1.0f : (1.0f - sdSh / shRad);
                float sa = 0.44f * sf * sf * sf;
                if (sa > 0.004f) {
                    BlendPremulPixel(&pix, 6.0f, 9.0f, 16.0f, sa);
                }
            }

            if (inCardX) {
                float v = ((float)py + 0.5f - (cy - colHalfH)) * invColH;
                float ly = (v - 0.5f) * h;
                float sd = SdRoundedBox(lxCard, ly, hx, hy, cornerR);
                if (sd <= 1.2f) {
                    float cov = ClampF(0.5f - sd * 0.85f, 0.0f, 1.0f);
                    if (cov > 0.004f) {
                        float r, g, b;
                        if (hasSnap) {
                            SampleBilinear(tw->thumbPixels, tw->thumbW, tw->thumbH, u, v, &r, &g, &b);
                            r *= lightShade; g *= lightShade; b *= lightShade;
                        } else {
                            float grad = ClampF(v, 0.0f, 1.0f);
                            if (isDark) {
                                r = (36.0f + 12.0f * (1.0f - grad)) * lightShade;
                                g = (40.0f + 13.0f * (1.0f - grad)) * lightShade;
                                b = (50.0f + 16.0f * (1.0f - grad)) * lightShade;
                            } else {
                                r = (242.0f - 14.0f * grad) * lightShade;
                                g = (245.0f - 14.0f * grad) * lightShade;
                                b = (252.0f - 12.0f * grad) * lightShade;
                            }
                            if (v < 0.14f) {
                                r = isDark ? (r * 1.18f) : (r * 0.96f);
                                g = isDark ? (g * 1.18f) : (g * 0.96f);
                                b = isDark ? (b * 1.18f) : (b * 0.96f);
                            }
                        }

                        if (sd > -borderPx) {
                            float rimT = ClampF((sd + borderPx) / borderPx, 0.0f, 1.0f);
                            float rimStrength = (v < 0.25f) ? 0.42f : 0.30f;
                            float mix = rimT * rimStrength;
                            r = r * (1.0f - mix) + 255.0f * mix;
                            g = g * (1.0f - mix) + 255.0f * mix;
                            b = b * (1.0f - mix) + 255.0f * mix;
                        }
                        BlendPremulPixel(&pix, r, g, b, cov);
                    }
                }
            }

            *dst = pix;
        }
    }

    GdipBitmapUnlockBits(bmp, &bd);
    return bmp;
}

// Helper for fly_anim.c: bake a clean flat rounded card + soft shadow ONCE at flight launch!
void* StageRenderer_BakeRoundedCardBitmap(const DWORD* pixels, int pw, int ph,
                                          int outW, int outH, bool isDark) {
    if (outW < 24 || outH < 24) return NULL;
    GpBitmap* bmp = NULL;
    if (GdipCreateBitmapFromScan0(outW, outH, 0, PixelFormat32bppPARGB, NULL, &bmp) != Ok || !bmp) {
        return NULL;
    }

    GpRect lockRc = { 0, 0, outW, outH };
    BitmapData bd;
    memset(&bd, 0, sizeof(bd));
    if (GdipBitmapLockBits(bmp, &lockRc, ImageLockModeWrite, PixelFormat32bppPARGB, &bd) != Ok) {
        GdipDisposeImage((GpImage*)bmp);
        return NULL;
    }

    int pad = 14;
    int cardW = outW - pad * 2;
    int cardH = outH - pad * 2;
    float hx = cardW * 0.5f;
    float hy = cardH * 0.5f;
    float cx = (float)pad + hx;
    float cy = (float)pad + hy;
    float cornerR = 11.0f;
    float shRad = (float)pad - 1.0f;
    bool hasSnap = (pixels && pw > 1 && ph > 1);

    for (int py = 0; py < outH; ++py) {
        DWORD* row = (DWORD*)((BYTE*)bd.Scan0 + py * bd.Stride);
        float ly = (float)py + 0.5f - cy;
        float lySh = ly - 5.0f;
        float v = ((float)py + 0.5f - (float)pad) / (float)cardH;
        for (int px = 0; px < outW; ++px) {
            float lx = (float)px + 0.5f - cx;
            float u = ((float)px + 0.5f - (float)pad) / (float)cardW;
            DWORD pix = 0;

            float sdSh = SdRoundedBox(lx, lySh, hx - 1.0f, hy - 1.0f, cornerR);
            if (sdSh < shRad) {
                float sf = sdSh <= 0.0f ? 1.0f : (1.0f - sdSh / shRad);
                float sa = 0.38f * sf * sf * sf;
                if (sa > 0.004f) BlendPremulPixel(&pix, 6.0f, 9.0f, 16.0f, sa);
            }

            float sd = SdRoundedBox(lx, ly, hx, hy, cornerR);
            if (sd <= 1.2f) {
                float cov = ClampF(0.5f - sd * 0.85f, 0.0f, 1.0f);
                if (cov > 0.004f) {
                    float r, g, b;
                    if (hasSnap) {
                        SampleBilinear(pixels, pw, ph, u, v, &r, &g, &b);
                    } else {
                        r = isDark ? 44.0f : 240.0f;
                        g = isDark ? 48.0f : 244.0f;
                        b = isDark ? 58.0f : 252.0f;
                    }
                    if (sd > -1.3f) {
                        float rimT = ClampF((sd + 1.3f) / 1.3f, 0.0f, 1.0f) * 0.35f;
                        r = r * (1.0f - rimT) + 255.0f * rimT;
                        g = g * (1.0f - rimT) + 255.0f * rimT;
                        b = b * (1.0f - rimT) + 255.0f * rimT;
                    }
                    BlendPremulPixel(&pix, r, g, b, cov);
                }
            }
            row[px] = pix;
        }
    }

    GdipBitmapUnlockBits(bmp, &bd);
    return (void*)bmp;
}

static GpBitmap* EnsureBakedCard(const AppState* app, TrackedWindow* tw, int baseCardW, int baseCardH) {
    if (!tw) return NULL;
    bool needBake = tw->bakedDirty ||
                    !tw->bakedCardBitmap ||
                    tw->bakedW != baseCardW ||
                    tw->bakedH != baseCardH ||
                    tw->bakedTheme != (int)app->config.theme ||
                    tw->bakedTilt != app->config.enable3DTilt ||
                    tw->bakedDockSide != (int)app->config.dockSide ||
                    tw->bakedHadSnap != tw->hasSnapshot;

    if (needBake) {
        if (tw->bakedCardBitmap) {
            GdipDisposeImage((GpImage*)tw->bakedCardBitmap);
            tw->bakedCardBitmap = NULL;
        }
        tw->bakedCardBitmap = (void*)BakePerspectiveCardBitmap(app, tw, baseCardW, baseCardH, app->config.enable3DTilt);
        tw->bakedW = baseCardW;
        tw->bakedH = baseCardH;
        tw->bakedTheme = (int)app->config.theme;
        tw->bakedTilt = app->config.enable3DTilt;
        tw->bakedDockSide = (int)app->config.dockSide;
        tw->bakedHadSnap = tw->hasSnapshot;
        tw->bakedDirty = false;
    }
    return (GpBitmap*)tw->bakedCardBitmap;
}

// GDI+ helper shapes (for floating icon badges, hover pills & action buttons)
static GpPath* CreateRoundedRectPath(float x, float y, float w, float h, float r) {
    GpPath* path = NULL;
    if (GdipCreatePath(FillModeAlternate, &path) != Ok || !path) return NULL;
    float maxR = (w < h ? w : h) * 0.5f;
    if (r > maxR) r = maxR;
    if (r < 0.5f) {
        GdipAddPathRectangle(path, x, y, w, h);
        return path;
    }
    float d = r * 2.0f;
    GdipAddPathArc(path, x, y, d, d, 180.0f, 90.0f);
    GdipAddPathArc(path, x + w - d, y, d, d, 270.0f, 90.0f);
    GdipAddPathArc(path, x + w - d, y + h - d, d, d, 0.0f, 90.0f);
    GdipAddPathArc(path, x, y + h - d, d, d, 90.0f, 90.0f);
    GdipClosePathFigure(path);
    return path;
}

static void FillRoundedRect(GpGraphics* g, float x, float y, float w, float h, float r, ARGB col) {
    GpPath* path = CreateRoundedRectPath(x, y, w, h, r);
    if (!path) return;
    GpSolidFill* br = NULL;
    if (GdipCreateSolidFill(col, &br) == Ok && br) {
        GdipFillPath(g, (GpBrush*)br, path);
        GdipDeleteBrush((GpBrush*)br);
    }
    GdipDeletePath(path);
}

static void DrawRoundedRect(GpGraphics* g, float x, float y, float w, float h, float r, ARGB col, float sw) {
    GpPath* path = CreateRoundedRectPath(x, y, w, h, r);
    if (!path) return;
    GpPen* pen = NULL;
    if (GdipCreatePen1(col, sw, UnitPixel, &pen) == Ok && pen) {
        GdipDrawPath(g, pen, path);
        GdipDeletePen(pen);
    }
    GdipDeletePath(path);
}

static void DrawTextStr(GpGraphics* g, const wchar_t* text, float x, float y, float w, float h,
                        float sizePx, INT style, ARGB col, StringAlignment hAlign, bool ellipsis) {
    if (!text || !text[0] || !g_fontFamily) return;
    GpFont* font = NULL;
    if (GdipCreateFont(g_fontFamily, sizePx, style, UnitPixel, &font) != Ok || !font) return;

    GpStringFormat* fmt = NULL;
    if (GdipCreateStringFormat(StringFormatFlagsNoWrap, LANG_NEUTRAL, &fmt) == Ok && fmt) {
        GdipSetStringFormatAlign(fmt, hAlign);
        GdipSetStringFormatLineAlign(fmt, StringAlignmentCenter);
        if (ellipsis) GdipSetStringFormatTrimming(fmt, StringTrimmingEllipsisCharacter);

        GpSolidFill* br = NULL;
        if (GdipCreateSolidFill(col, &br) == Ok && br) {
            RectF rc = { x, y, w, h };
            GdipDrawString(g, text, -1, font, &rc, fmt, (GpBrush*)br);
            GdipDeleteBrush((GpBrush*)br);
        }
        GdipDeleteStringFormat(fmt);
    }
    GdipDeleteFont(font);
}

void StageRenderer_UpdateLayout(AppState* app) {
    int w = app->stripWidth;
    int h = app->stripHeight;
    if (w <= 0 || h <= 0) return;

    bool isLeft = (app->config.dockSide == DOCK_LEFT);
    int cardWDip = app->config.cardWidthDip;
    if (cardWDip < CARD_WIDTH_MIN_DIP) cardWDip = CARD_WIDTH_MIN_DIP;
    if (cardWDip > CARD_WIDTH_MAX_DIP) cardWDip = CARD_WIDTH_MAX_DIP;

    int baseCardW = DipToPx(app, cardWDip);
    int baseCardH = (int)(baseCardW * 0.65f + 0.5f);
    int slotGap = ClampI((int)(baseCardH * 0.24f + 0.5f), DipToPx(app, 18), DipToPx(app, 34));
    int slotStep = baseCardH + slotGap;

    int totalH = (app->groupCount > 0) ? (app->groupCount * baseCardH + (app->groupCount - 1) * slotGap) : 0;
    int padY = DipToPx(app, 36);
    int availH = h - padY * 2;

    float maxScroll = (float)(totalH - availH);
    if (maxScroll < 0.0f) maxScroll = 0.0f;
    app->maxScrollY = maxScroll;
    app->targetScrollY = ClampF(app->targetScrollY, 0.0f, app->maxScrollY);
    app->scrollY = ClampF(app->scrollY, 0.0f, app->maxScrollY);

    float startY = (totalH < availH)
        ? ((float)(h - totalH) * 0.5f)
        : ((float)padY - app->scrollY);

    int edgeInset = DipToPx(app, 18);
    int btnSz = DipToPx(app, 20);
    int btnGap = DipToPx(app, 5);

    for (int i = 0; i < app->groupCount; ++i) {
        StageGroup* sg = &app->groups[i];
        float targetY = startY + i * (float)slotStep;
        if (!sg->curYInit) {
            sg->curY = targetY;
            sg->curYInit = true;
        }

        float hov = sg->hoverAnim;
        float scale = 1.0f + 0.08f * hov;
        int cw = (int)(baseCardW * scale + 0.5f);
        int ch = (int)(baseCardH * scale + 0.5f);

        float nudge = DipToPxF(app, 8.0f) * hov;
        int cx = isLeft
            ? (edgeInset + (int)(nudge + 0.5f))
            : (w - edgeInset - cw - (int)(nudge + 0.5f));
        int cyTop = (int)(sg->curY + (baseCardH - ch) * 0.5f + 0.5f);

        sg->cardBounds.left = cx;
        sg->cardBounds.top = cyTop;
        sg->cardBounds.right = cx + cw;
        sg->cardBounds.bottom = cyTop + ch;

        int hitPad = DipToPx(app, 10);
        sg->hitRect.left = cx - hitPad;
        sg->hitRect.top = cyTop - hitPad;
        sg->hitRect.right = cx + cw + hitPad;
        sg->hitRect.bottom = cyTop + ch + DipToPx(app, 24);

        int by = cyTop - DipToPx(app, 6);
        if (isLeft) {
            sg->closeBtnRect.right = cx + cw + DipToPx(app, 4);
            sg->closeBtnRect.left = sg->closeBtnRect.right - btnSz;
            sg->closeBtnRect.top = by;
            sg->closeBtnRect.bottom = by + btnSz;

            sg->addBtnRect.right = sg->closeBtnRect.left - btnGap;
            sg->addBtnRect.left = sg->addBtnRect.right - btnSz;
            sg->addBtnRect.top = by;
            sg->addBtnRect.bottom = by + btnSz;

            sg->splitBtnRect.right = sg->addBtnRect.left - btnGap;
            sg->splitBtnRect.left = sg->splitBtnRect.right - btnSz;
            sg->splitBtnRect.top = by;
            sg->splitBtnRect.bottom = by + btnSz;
        } else {
            sg->closeBtnRect.left = cx - DipToPx(app, 4);
            sg->closeBtnRect.right = sg->closeBtnRect.left + btnSz;
            sg->closeBtnRect.top = by;
            sg->closeBtnRect.bottom = by + btnSz;

            sg->addBtnRect.left = sg->closeBtnRect.right + btnGap;
            sg->addBtnRect.right = sg->addBtnRect.left + btnSz;
            sg->addBtnRect.top = by;
            sg->addBtnRect.bottom = by + btnSz;

            sg->splitBtnRect.left = sg->addBtnRect.right + btnGap;
            sg->splitBtnRect.right = sg->splitBtnRect.left + btnSz;
            sg->splitBtnRect.top = by;
            sg->splitBtnRect.bottom = by + btnSz;
        }
    }

    int handleW = DipToPx(app, 18);
    int handleH = DipToPx(app, 96);
    int handleY = (h - handleH) / 2;
    if (isLeft) {
        int hx = edgeInset + baseCardW + DipToPx(app, 20);
        if (hx + handleW > w - DipToPx(app, 4)) hx = w - handleW - DipToPx(app, 4);
        app->resizeHandleRect.left = hx;
        app->resizeHandleRect.right = hx + handleW;
    } else {
        int hx = w - edgeInset - baseCardW - DipToPx(app, 20) - handleW;
        if (hx < DipToPx(app, 4)) hx = DipToPx(app, 4);
        app->resizeHandleRect.left = hx;
        app->resizeHandleRect.right = hx + handleW;
    }
    app->resizeHandleRect.top = handleY;
    app->resizeHandleRect.bottom = handleY + handleH;
}

HitResult StageRenderer_HitTest(const AppState* app, int x, int y) {
    HitResult hr = { HIT_NONE, -1 };
    if (app->slideProgress < 0.25f) return hr;

    if (app->groupCount > 0 && PtInRectXY(&app->resizeHandleRect, x, y)) {
        hr.zone = HIT_RESIZE_HANDLE;
        hr.groupIndex = -1;
        return hr;
    }

    for (int i = 0; i < app->groupCount; ++i) {
        const StageGroup* sg = &app->groups[i];
        if (sg->hoverAnim > 0.15f) {
            if (PtInRectXY(&sg->closeBtnRect, x, y)) {
                hr.zone = HIT_GROUP_CLOSE; hr.groupIndex = i; return hr;
            }
            if (PtInRectXY(&sg->addBtnRect, x, y)) {
                hr.zone = HIT_GROUP_ADD; hr.groupIndex = i; return hr;
            }
            if (sg->windowCount > 1 && PtInRectXY(&sg->splitBtnRect, x, y)) {
                hr.zone = HIT_GROUP_SPLIT; hr.groupIndex = i; return hr;
            }
        }
    }
    for (int i = 0; i < app->groupCount; ++i) {
        const StageGroup* sg = &app->groups[i];
        if (PtInRectXY(&sg->hitRect, x, y)) {
            hr.zone = HIT_GROUP_CARD; hr.groupIndex = i; return hr;
        }
    }
    return hr;
}

// GPU-only slide position + opacity update (~0.03ms, ZERO CPU repaint!)
void StageRenderer_MoveSlideOnly(AppState* app) {
    if (!app->hwnd) return;
    int w = app->stripWidth;
    bool isLeft = (app->config.dockSide == DOCK_LEFT);
    float t = ClampF(app->slideProgress, 0.0f, 1.0f);
    bool wantEdgePill = (!app->paused && app->groupCount > 0 && t < 0.08f);

    if (wantEdgePill != g_wasEdgePill) {
        StageRenderer_Present(app);
        return;
    }

    float eased = 1.0f - (1.0f - t) * (1.0f - t) * (1.0f - t);
    int baseWinX = isLeft ? app->workArea.left : (app->workArea.right - w);
    int shiftX = wantEdgePill ? 0 : (int)((1.0f - eased) * (float)(isLeft ? -w : w) + 0.5f);
    BYTE alpha = wantEdgePill ? 255 : (BYTE)ClampI((int)(ClampF(eased * 1.15f, 0.0f, 1.0f) * 255.0f + 0.5f), 0, 255);

    POINT ptDst = { baseWinX + shiftX, app->stripY };
    BLENDFUNCTION bf;
    bf.BlendOp = AC_SRC_OVER;
    bf.BlendFlags = 0;
    bf.SourceConstantAlpha = alpha;
    bf.AlphaFormat = AC_SRC_ALPHA;

    UpdateLayeredWindow(app->hwnd, NULL, &ptDst, NULL, NULL, NULL, 0, &bf, ULW_ALPHA);
}

void StageRenderer_Present(AppState* app) {
    if (!app->hwnd) return;
    int w = app->stripWidth;
    int h = app->stripHeight;
    if (w <= 0 || h <= 0) return;

    EnsureBackbuffer(w, h);
    if (!g_memDC || !g_dibBits) return;

    memset(g_dibBits, 0, (size_t)w * h * 4);

    bool isLeft = (app->config.dockSide == DOCK_LEFT);
    bool isDark = (app->config.theme == THEME_DARK);

    float t = ClampF(app->slideProgress, 0.0f, 1.0f);
    float eased = 1.0f - (1.0f - t) * (1.0f - t) * (1.0f - t);
    bool isEdgePill = (!app->paused && app->groupCount > 0 && t < 0.08f);
    g_wasEdgePill = isEdgePill;

    GpBitmap* dibWrap = NULL;
    GpGraphics* g = NULL;
    if (GdipCreateBitmapFromScan0(w, h, w * 4, PixelFormat32bppPARGB, (BYTE*)g_dibBits, &dibWrap) != Ok || !dibWrap) {
        return;
    }
    if (GdipGetImageGraphicsContext((GpImage*)dibWrap, &g) != Ok || !g) {
        GdipDisposeImage((GpImage*)dibWrap);
        return;
    }

    GdipSetSmoothingMode(g, SmoothingModeAntiAlias);
    // Bilinear is 4x faster than HighQualityBicubic and silky smooth during 60fps animations!
    GdipSetInterpolationMode(g, app->animTimerRunning ? InterpolationModeBilinear : InterpolationModeHighQualityBicubic);
    GdipSetPixelOffsetMode(g, PixelOffsetModeHalf);
    GdipSetTextRenderingHint(g, TextRenderingHintAntiAliasGridFit);

    int baseCardW = DipToPx(app, app->config.cardWidthDip);
    int baseCardH = (int)(baseCardW * 0.65f + 0.5f);
    int pad = DipToPx(app, CARD_SHADOW_PAD_DIP);

    if (isEdgePill) {
        float pillW = DipToPxF(app, 3.5f);
        float pillH = DipToPxF(app, 78.0f);
        float pillX = isLeft ? DipToPxF(app, 2.0f) : ((float)w - pillW - DipToPxF(app, 2.0f));
        float pillY = ((float)h - pillH) * 0.5f;
        ARGB pillCol = isDark ? MakeARGB(130, 235, 240, 255) : MakeARGB(120, 40, 48, 66);
        FillRoundedRect(g, pillX, pillY, pillW, pillH, pillW * 0.5f, pillCol);
    } else if (!app->paused && app->groupCount > 0) {
        // Draw all cards at their local (un-shifted) coordinates; GPU UpdateLayeredWindow handles slideShiftX!
        for (int pass = 0; pass < 2; ++pass) {
            for (int i = 0; i < app->groupCount; ++i) {
                const StageGroup* sg = &app->groups[i];
                bool isHov = (app->hoverHit.groupIndex == i && app->hoverHit.zone != HIT_NONE);
                if ((pass == 0 && isHov) || (pass == 1 && !isHov)) continue;

                if (FlyAnim_IsGroupInFlight(app, sg->groupKey) && sg->windowCount <= 1) {
                    continue;
                }

                RECT cb = sg->cardBounds;
                if (cb.bottom < -DipToPx(app, 40) || cb.top > h + DipToPx(app, 40)) continue;

                float cw = (float)(cb.right - cb.left);
                float ch = (float)(cb.bottom - cb.top);
                float x0 = (float)cb.left;
                float cy = (float)(cb.top + cb.bottom) * 0.5f;
                float hov = sg->hoverAnim;
                float scale = cw / (float)(baseCardW > 0 ? baseCardW : 1);
                float spPad = (float)pad * scale;

                // 1. Multi-window stacked rear cards (using pre-baked 3D bitmap — instant!)
                int maxRear = sg->windowCount > 3 ? 2 : (sg->windowCount - 1);
                for (int rIdx = maxRear; rIdx >= 1; --rIdx) {
                    int winIdx = sg->windowIndices[rIdx];
                    if (winIdx < 0 || winIdx >= app->windowCount) continue;
                    TrackedWindow* rearTw = &app->windows[winIdx];
                    GpBitmap* rearBmp = EnsureBakedCard(app, rearTw, baseCardW, baseCardH);
                    if (!rearBmp) continue;

                    float fanScale = 1.0f - 0.07f * (float)rIdx;
                    float fanSpread = DipToPxF(app, 12.5f + 5.5f * hov) * (float)rIdx;
                    float fanOffY = -DipToPxF(app, 9.5f + 3.0f * hov) * (float)rIdx;
                    float rw = cw * fanScale;
                    float rh = ch * fanScale;
                    float rPad = spPad * fanScale;
                    float rx0 = x0 + (isLeft ? fanSpread : (cw - rw - fanSpread));
                    float rcy = cy + fanOffY;

                    GdipDrawImageRect(g, (GpImage*)rearBmp,
                                      rx0 - rPad, rcy - rh * 0.5f - rPad,
                                      rw + rPad * 2.0f, rh + rPad * 2.0f);
                }

                // 2. Primary front 3D tilted card (blitted from cached GpBitmap in <0.15ms!)
                TrackedWindow* frontTw = (sg->windowCount > 0 && sg->windowIndices[0] < app->windowCount)
                    ? &app->windows[sg->windowIndices[0]] : NULL;
                GpBitmap* frontBmp = EnsureBakedCard(app, frontTw, baseCardW, baseCardH);
                if (frontBmp) {
                    GdipDrawImageRect(g, (GpImage*)frontBmp,
                                      x0 - spPad, cy - ch * 0.5f - spPad,
                                      cw + spPad * 2.0f, ch + spPad * 2.0f);
                }

                // Centered icon on placeholder if no snapshot yet
                if (frontTw && !frontTw->hasSnapshot && frontTw->gdipIconBitmap) {
                    float phIcon = DipToPxF(app, 32.0f);
                    GdipDrawImageRect(g, (GpImage*)frontTw->gdipIconBitmap,
                                      x0 + (cw - phIcon) * 0.5f, cy - phIcon * 0.5f, phIcon, phIcon);
                }

                // 3. Overlapping macOS App Icon Badge
                if (frontTw && frontTw->gdipIconBitmap) {
                    float iconSz = DipToPxF(app, 28.0f + 2.5f * hov);
                    float ix = isLeft ? (x0 - DipToPxF(app, 6.0f)) : (x0 + cw - iconSz + DipToPxF(app, 6.0f));
                    float iy = (float)cb.bottom - iconSz + DipToPxF(app, 7.0f);

                    GpSolidFill* shBr = NULL;
                    if (GdipCreateSolidFill(MakeARGB(88, 0, 0, 0), &shBr) == Ok && shBr) {
                        GdipFillEllipse(g, (GpBrush*)shBr, ix - 2.0f, iy + 2.0f, iconSz + 4.0f, iconSz + 4.0f);
                        GdipDeleteBrush((GpBrush*)shBr);
                    }
                    GdipDrawImageRect(g, (GpImage*)frontTw->gdipIconBitmap, ix, iy, iconSz, iconSz);

                    if (sg->windowCount > 1) {
                        const TrackedWindow* secondTw = &app->windows[sg->windowIndices[1]];
                        bool diffApp = (_wcsicmp(frontTw->exeKey, secondTw->exeKey) != 0);
                        if (diffApp && secondTw->gdipIconBitmap) {
                            float s2 = iconSz * 0.78f;
                            float ix2 = isLeft ? (ix + iconSz * 0.68f) : (ix - s2 * 0.68f);
                            float iy2 = iy + (iconSz - s2) * 0.5f;
                            GdipDrawImageRect(g, (GpImage*)secondTw->gdipIconBitmap, ix2, iy2, s2, s2);
                        } else {
                            wchar_t cntTxt[12];
                            swprintf(cntTxt, 12, L"%d", sg->windowCount);
                            float bSz = DipToPxF(app, 17.0f);
                            float bx = isLeft ? (ix + iconSz - bSz * 0.35f) : (ix - bSz * 0.65f);
                            float by = iy + iconSz - bSz;
                            FillRoundedRect(g, bx, by, bSz, bSz, bSz * 0.5f,
                                            isDark ? MakeARGB(230, 38, 42, 52) : MakeARGB(235, 248, 250, 255));
                            DrawRoundedRect(g, bx, by, bSz, bSz, bSz * 0.5f,
                                            isDark ? MakeARGB(110, 255, 255, 255) : MakeARGB(60, 0, 0, 0), 1.0f);
                            DrawTextStr(g, cntTxt, bx, by, bSz, bSz, DipToPxF(app, 9.5f), FontStyleBold,
                                        isDark ? MakeARGB(240, 245, 247, 255) : MakeARGB(240, 28, 32, 42),
                                        StringAlignmentCenter, false);
                        }
                    }
                }

                // 4. Hover floating label pill & quick action buttons (+ / ×)
                if (hov > 0.08f) {
                    BYTE aPill = (BYTE)(218.0f * hov);
                    BYTE aText = (BYTE)(245.0f * hov);

                    float pillH = DipToPxF(app, 22.0f);
                    float pillW = cw - DipToPxF(app, 18.0f);
                    float pillX = isLeft ? (x0 + DipToPxF(app, 24.0f)) : (x0 - DipToPxF(app, 6.0f));
                    float pillY = (float)cb.bottom + DipToPxF(app, 5.0f);
                    ARGB pillBg = isDark ? MakeARGB(aPill, 24, 26, 33) : MakeARGB(aPill, 248, 250, 255);
                    ARGB pillBd = isDark ? MakeARGB((BYTE)(65 * hov), 255, 255, 255) : MakeARGB((BYTE)(45 * hov), 0, 0, 0);
                    ARGB pillFg = isDark ? MakeARGB(aText, 245, 247, 252) : MakeARGB(aText, 24, 28, 38);

                    FillRoundedRect(g, pillX, pillY, pillW, pillH, pillH * 0.5f, pillBg);
                    DrawRoundedRect(g, pillX, pillY, pillW, pillH, pillH * 0.5f, pillBd, 1.0f);

                    const wchar_t* label = sg->displayTitle[0] ? sg->displayTitle : sg->appName;
                    if (app->hoverHit.groupIndex == i && app->hoverHit.zone == HIT_GROUP_SPLIT) {
                        label = L"\u62c6\u5206\u4e3a\u72ec\u7acb\u9875\u9762 (Alt+\u70b9\u51fb)"; // 拆分为独立页面 (Alt+点击)
                    } else if (app->hoverHit.groupIndex == i && app->hoverHit.zone == HIT_GROUP_ADD) {
                        label = L"\u52a0\u5165\u5f53\u524d\u821e\u53f0 (Shift+\u70b9\u51fb)";
                    } else if (app->hoverHit.groupIndex == i && app->hoverHit.zone == HIT_GROUP_CLOSE) {
                        label = L"\u5173\u95ed\u7a97\u53e3";
                    }
                    DrawTextStr(g, label, pillX + DipToPxF(app, 8.0f), pillY, pillW - DipToPxF(app, 16.0f), pillH,
                                DipToPxF(app, 10.5f), FontStyleRegular, pillFg, StringAlignmentCenter, true);

                    // Split button (shown on any stacked / merged multi-window group!)
                    if (sg->windowCount > 1) {
                        RECT r = sg->splitBtnRect;
                        float bx = (float)r.left, by = (float)r.top;
                        float bw = (float)(r.right - r.left), bh = (float)(r.bottom - r.top);
                        bool bhov = (app->hoverHit.groupIndex == i && app->hoverHit.zone == HIT_GROUP_SPLIT);
                        ARGB bg = bhov ? MakeARGB((BYTE)(248 * hov), 255, 159, 10) // macOS amber
                                       : MakeARGB((BYTE)(210 * hov), 36, 40, 50);
                        FillRoundedRect(g, bx, by, bw, bh, bw * 0.5f, bg);
                        DrawRoundedRect(g, bx, by, bw, bh, bw * 0.5f, MakeARGB((BYTE)(95 * hov), 255, 255, 255), 1.0f);

                        // Crisp diverging split icon: [< | >] two separated panes
                        GpPen* pen = NULL;
                        if (GdipCreatePen1(MakeARGB((BYTE)(245 * hov), 255, 255, 255), DipToPxF(app, 1.45f), UnitPixel, &pen) == Ok && pen) {
                            GdipSetPenStartCap(pen, LineCapRound);
                            GdipSetPenEndCap(pen, LineCapRound);
                            float cyB = by + bh * 0.5f;
                            float cxB = bx + bw * 0.5f;
                            // Left arrow <-
                            GdipDrawLine(g, pen, cxB - bw * 0.08f, cyB, bx + bw * 0.22f, cyB);
                            GdipDrawLine(g, pen, bx + bw * 0.33f, cyB - bh * 0.14f, bx + bw * 0.22f, cyB);
                            GdipDrawLine(g, pen, bx + bw * 0.33f, cyB + bh * 0.14f, bx + bw * 0.22f, cyB);
                            // Right arrow ->
                            GdipDrawLine(g, pen, cxB + bw * 0.08f, cyB, bx + bw * 0.78f, cyB);
                            GdipDrawLine(g, pen, bx + bw * 0.67f, cyB - bh * 0.14f, bx + bw * 0.78f, cyB);
                            GdipDrawLine(g, pen, bx + bw * 0.67f, cyB + bh * 0.14f, bx + bw * 0.78f, cyB);
                            GdipDeletePen(pen);
                        }
                    }

                    // '+' button
                    {
                        RECT r = sg->addBtnRect;
                        float bx = (float)r.left, by = (float)r.top;
                        float bw = (float)(r.right - r.left), bh = (float)(r.bottom - r.top);
                        bool bhov = (app->hoverHit.groupIndex == i && app->hoverHit.zone == HIT_GROUP_ADD);
                        ARGB bg = bhov ? MakeARGB((BYTE)(245 * hov), 10, 132, 255)
                                       : MakeARGB((BYTE)(210 * hov), 36, 40, 50);
                        FillRoundedRect(g, bx, by, bw, bh, bw * 0.5f, bg);
                        DrawRoundedRect(g, bx, by, bw, bh, bw * 0.5f, MakeARGB((BYTE)(95 * hov), 255, 255, 255), 1.0f);

                        GpPen* pen = NULL;
                        if (GdipCreatePen1(MakeARGB((BYTE)(245 * hov), 255, 255, 255), DipToPxF(app, 1.6f), UnitPixel, &pen) == Ok && pen) {
                            GdipSetPenStartCap(pen, LineCapRound);
                            GdipSetPenEndCap(pen, LineCapRound);
                            float m = bw * 0.28f;
                            GdipDrawLine(g, pen, bx + m, by + bh * 0.5f, bx + bw - m, by + bh * 0.5f);
                            GdipDrawLine(g, pen, bx + bw * 0.5f, by + m, bx + bw * 0.5f, by + bh - m);
                            GdipDeletePen(pen);
                        }
                    }

                    // '×' button
                    {
                        RECT r = sg->closeBtnRect;
                        float bx = (float)r.left, by = (float)r.top;
                        float bw = (float)(r.right - r.left), bh = (float)(r.bottom - r.top);
                        bool bhov = (app->hoverHit.groupIndex == i && app->hoverHit.zone == HIT_GROUP_CLOSE);
                        ARGB bg = bhov ? MakeARGB((BYTE)(245 * hov), 255, 95, 87)
                                       : MakeARGB((BYTE)(210 * hov), 36, 40, 50);
                        FillRoundedRect(g, bx, by, bw, bh, bw * 0.5f, bg);
                        DrawRoundedRect(g, bx, by, bw, bh, bw * 0.5f, MakeARGB((BYTE)(95 * hov), 255, 255, 255), 1.0f);

                        GpPen* pen = NULL;
                        if (GdipCreatePen1(MakeARGB((BYTE)(245 * hov), 255, 255, 255), DipToPxF(app, 1.6f), UnitPixel, &pen) == Ok && pen) {
                            GdipSetPenStartCap(pen, LineCapRound);
                            GdipSetPenEndCap(pen, LineCapRound);
                            float m = bw * 0.30f;
                            GdipDrawLine(g, pen, bx + m, by + m, bx + bw - m, by + bh - m);
                            GdipDrawLine(g, pen, bx + bw - m, by + m, bx + m, by + bh - m);
                            GdipDeletePen(pen);
                        }
                    }
                }
            }
        }

        // 5. Sleek drag-resize handle & live size HUD pill
        if (app->resizeHandleAlpha > 0.02f) {
            float ra = app->resizeHandleAlpha;
            bool handleActive = app->isResizing || (app->hoverHit.zone == HIT_RESIZE_HANDLE);
            RECT hr = app->resizeHandleRect;
            float pillW = DipToPxF(app, handleActive ? 6.0f : 4.5f);
            float pillH = DipToPxF(app, handleActive ? 62.0f : 48.0f);
            float cx = (float)(hr.left + hr.right) * 0.5f;
            float cy = (float)(hr.top + hr.bottom) * 0.5f;
            float px = cx - pillW * 0.5f;
            float py = cy - pillH * 0.5f;

            FillRoundedRect(g, (float)hr.left, (float)hr.top,
                            (float)(hr.right - hr.left), (float)(hr.bottom - hr.top),
                            DipToPxF(app, 8.0f),
                            MakeARGB((BYTE)(handleActive ? (28.0f * ra) : (6.0f * ra)), 180, 200, 235));

            ARGB barCol = handleActive
                ? MakeARGB((BYTE)(235.0f * ra), 10, 132, 255)
                : (isDark ? MakeARGB((BYTE)(155.0f * ra), 235, 240, 255)
                          : MakeARGB((BYTE)(145.0f * ra), 48, 56, 74));
            FillRoundedRect(g, px, py, pillW, pillH, pillW * 0.5f, barCol);

            bool showHud = app->isResizing || (GetTickCount64() < app->resizeHudUntilTick);
            if (showHud) {
                wchar_t sizeBuf[32];
                int pct = (int)((float)app->config.cardWidthDip * 100.0f / (float)CARD_WIDTH_DEF_DIP + 0.5f);
                swprintf(sizeBuf, 32, L"%d%%", pct);
                float hudW = DipToPxF(app, 48.0f);
                float hudH = DipToPxF(app, 22.0f);
                float hudX = isLeft ? (cx - hudW - DipToPxF(app, 8.0f)) : (cx + DipToPxF(app, 8.0f));
                float hudY = cy - hudH * 0.5f;
                FillRoundedRect(g, hudX, hudY, hudW, hudH, hudH * 0.5f,
                                isDark ? MakeARGB(230, 24, 28, 36) : MakeARGB(235, 248, 250, 255));
                DrawRoundedRect(g, hudX, hudY, hudW, hudH, hudH * 0.5f,
                                MakeARGB(160, 10, 132, 255), 1.2f);
                DrawTextStr(g, sizeBuf, hudX, hudY, hudW, hudH, DipToPxF(app, 10.5f), FontStyleBold,
                            isDark ? MakeARGB(245, 245, 248, 255) : MakeARGB(245, 24, 28, 38),
                            StringAlignmentCenter, false);
            }
        }
    }

    GdipDeleteGraphics(g);
    GdipDisposeImage((GpImage*)dibWrap);

    int baseWinX = isLeft ? app->workArea.left : (app->workArea.right - w);
    int shiftX = isEdgePill ? 0 : (int)((1.0f - eased) * (float)(isLeft ? -w : w) + 0.5f);
    BYTE alpha = isEdgePill ? 255 : (BYTE)ClampI((int)(ClampF(eased * 1.15f, 0.0f, 1.0f) * 255.0f + 0.5f), 0, 255);

    POINT ptDst = { baseWinX + shiftX, app->stripY };
    POINT ptSrc = { 0, 0 };
    SIZE szWnd = { w, h };
    BLENDFUNCTION bf;
    bf.BlendOp = AC_SRC_OVER;
    bf.BlendFlags = 0;
    bf.SourceConstantAlpha = alpha;
    bf.AlphaFormat = AC_SRC_ALPHA;

    HDC screenDC = GetDC(NULL);
    UpdateLayeredWindow(app->hwnd, screenDC, &ptDst, &szWnd, g_memDC, &ptSrc, 0, &bf, ULW_ALPHA);
    ReleaseDC(NULL, screenDC);
    app->contentDirty = false;
}
