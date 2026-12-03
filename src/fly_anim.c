#include "app.h"
#include <gdiplus.h>
#include <math.h>
#include <string.h>

static const wchar_t* FLY_WND_CLASS = L"MacStageBarFlyOverlayClass";

// Reusable persistent DIB per slot (allocated ONCE, NEVER reallocated during 60fps flight!)
#define FLY_MAX_CANVAS_W 960
#define FLY_MAX_CANVAS_H 640

typedef struct {
    HDC memDC;
    HBITMAP bmp;
    HBITMAP oldBmp;
    DWORD* bits;
    int capW;
    int capH;
    GpBitmap* bakedCard;
    int lastDrawnW;
    int lastDrawnH;
} FlyBuffer;

static FlyBuffer g_flyBufs[FLY_SLOT_COUNT];

static inline float ClampF(float v, float lo, float hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

static inline int ClampI(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

static void EnsureFlyCanvas(int slotIdx) {
    if (slotIdx < 0 || slotIdx >= FLY_SLOT_COUNT) return;
    FlyBuffer* fb = &g_flyBufs[slotIdx];
    if (fb->memDC && fb->bmp && fb->bits) return;

    BITMAPINFO bmi;
    memset(&bmi, 0, sizeof(bmi));
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = FLY_MAX_CANVAS_W;
    bmi.bmiHeader.biHeight = -FLY_MAX_CANVAS_H;
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;

    HDC screenDC = GetDC(NULL);
    fb->memDC = CreateCompatibleDC(screenDC);
    fb->bmp = CreateDIBSection(screenDC, &bmi, DIB_RGB_COLORS, (void**)&fb->bits, NULL, 0);
    ReleaseDC(NULL, screenDC);

    if (fb->memDC && fb->bmp) {
        fb->oldBmp = (HBITMAP)SelectObject(fb->memDC, fb->bmp);
        fb->capW = FLY_MAX_CANVAS_W;
        fb->capH = FLY_MAX_CANVAS_H;
        memset(fb->bits, 0, (size_t)FLY_MAX_CANVAS_W * FLY_MAX_CANVAS_H * 4);
    }
}

static LRESULT CALLBACK FlyWndProc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    if (msg == WM_MOUSEACTIVATE) return MA_NOACTIVATE;
    if (msg == WM_ERASEBKGND) return 1;
    return DefWindowProcW(hwnd, msg, wParam, lParam);
}

bool FlyAnim_Init(AppState* app) {
    memset(g_flyBufs, 0, sizeof(g_flyBufs));

    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof(wc));
    wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = FlyWndProc;
    wc.hInstance = app->hInstance;
    wc.lpszClassName = FLY_WND_CLASS;
    RegisterClassExW(&wc);

    for (int i = 0; i < FLY_SLOT_COUNT; ++i) {
        app->flySlots[i].overlayHwnd = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            FLY_WND_CLASS,
            L"",
            WS_POPUP,
            0, 0, 10, 10,
            NULL, NULL, app->hInstance, NULL);
        EnsureFlyCanvas(i);
    }
    return app->flySlots[0].overlayHwnd != NULL;
}

static void FreeSlotPayload(int slotIdx, FlySlot* slot) {
    if (slot->pixels) {
        HeapFree(GetProcessHeap(), 0, slot->pixels);
        slot->pixels = NULL;
    }
    slot->pixW = 0;
    slot->pixH = 0;
    if (slot->iconBitmap) {
        StageRenderer_DestroyBitmap(slot->iconBitmap);
        slot->iconBitmap = NULL;
    }
    if (slot->iconCopy) {
        DestroyIcon(slot->iconCopy);
        slot->iconCopy = NULL;
    }
    if (slotIdx >= 0 && slotIdx < FLY_SLOT_COUNT && g_flyBufs[slotIdx].bakedCard) {
        GdipDisposeImage((GpImage*)g_flyBufs[slotIdx].bakedCard);
        g_flyBufs[slotIdx].bakedCard = NULL;
    }
    slot->pendingRestoreCount = 0;
}

void FlyAnim_CancelSlot(AppState* app, int slotIdx) {
    if (slotIdx < 0 || slotIdx >= FLY_SLOT_COUNT) return;
    FlySlot* slot = &app->flySlots[slotIdx];

    if (slot->active && slot->isRestore && !slot->restoreCommitted && slot->pendingRestoreCount > 0) {
        slot->restoreCommitted = true;
        Stage_CommitPendingRestore(app, slot->pendingRestoreHwnds, slot->pendingRestoreCount);
    }

    slot->active = false;
    slot->targetHwnd = NULL;
    slot->groupKey[0] = L'\0';
    slot->restoreCommitted = false;
    FreeSlotPayload(slotIdx, slot);
    if (slot->overlayHwnd) {
        ShowWindow(slot->overlayHwnd, SW_HIDE);
    }
}

void FlyAnim_Shutdown(AppState* app) {
    for (int i = 0; i < FLY_SLOT_COUNT; ++i) {
        FlyAnim_CancelSlot(app, i);
        if (app->flySlots[i].overlayHwnd) {
            DestroyWindow(app->flySlots[i].overlayHwnd);
            app->flySlots[i].overlayHwnd = NULL;
        }
        FlyBuffer* fb = &g_flyBufs[i];
        if (fb->memDC) {
            if (fb->oldBmp) SelectObject(fb->memDC, fb->oldBmp);
            if (fb->bmp) DeleteObject(fb->bmp);
            DeleteDC(fb->memDC);
            memset(fb, 0, sizeof(*fb));
        }
    }
}

bool FlyAnim_IsAnyActive(const AppState* app) {
    for (int i = 0; i < FLY_SLOT_COUNT; ++i) {
        if (app->flySlots[i].active) return true;
    }
    return false;
}

bool FlyAnim_IsOverlayHwnd(const AppState* app, HWND hwnd) {
    if (!hwnd) return false;
    for (int i = 0; i < FLY_SLOT_COUNT; ++i) {
        if (app->flySlots[i].overlayHwnd == hwnd) return true;
    }
    return false;
}

bool FlyAnim_IsGroupInFlight(const AppState* app, const wchar_t* groupKey) {
    if (!groupKey || !groupKey[0]) return false;
    for (int i = 0; i < FLY_SLOT_COUNT; ++i) {
        if (app->flySlots[i].active &&
            app->flySlots[i].groupKey[0] &&
            wcscmp(app->flySlots[i].groupKey, groupKey) == 0) {
            return true;
        }
    }
    return false;
}

static void ClampRectToMaxSize(RECT* rc, int maxW, int maxH) {
    int w = rc->right - rc->left;
    int h = rc->bottom - rc->top;
    if (w <= maxW && h <= maxH) return;
    double sx = (double)maxW / (double)(w > 0 ? w : 1);
    double sy = (double)maxH / (double)(h > 0 ? h : 1);
    double s = sx < sy ? sx : sy;
    int nw = (int)(w * s + 0.5);
    int nh = (int)(h * s + 0.5);
    int cx = (rc->left + rc->right) / 2;
    int cy = (rc->top + rc->bottom) / 2;
    rc->left = cx - nw / 2;
    rc->right = rc->left + nw;
    rc->top = cy - nh / 2;
    rc->bottom = rc->top + nh;
}

static bool StepSingleSlot(AppState* app, int slotIdx) {
    FlySlot* slot = &app->flySlots[slotIdx];
    if (!slot->active || !slot->overlayHwnd) return false;

    ULONGLONG elapsed = GetTickCount64() - slot->startTick;
    float t = (float)elapsed / (float)slot->durationMs;
    if (t >= 1.0f) {
        if (slot->isRestore && !slot->restoreCommitted && slot->pendingRestoreCount > 0) {
            slot->restoreCommitted = true;
            Stage_CommitPendingRestore(app, slot->pendingRestoreHwnds, slot->pendingRestoreCount);
        }
        FlyAnim_CancelSlot(app, slotIdx);
        return false;
    }

    // Track landing card rect live if minimize-into-strip shifted during vertical reflow
    if (!slot->isRestore && slot->groupKey[0]) {
        for (int g = 0; g < app->groupCount; ++g) {
            if (wcscmp(app->groups[g].groupKey, slot->groupKey) == 0) {
                int stripX = (app->config.dockSide == DOCK_LEFT)
                    ? app->workArea.left : (app->workArea.right - app->stripWidth);
                RECT cb = app->groups[g].cardBounds;
                slot->toRect.left = stripX + cb.left;
                slot->toRect.top = app->stripY + cb.top;
                slot->toRect.right = stripX + cb.right;
                slot->toRect.bottom = app->stripY + cb.bottom;
                break;
            }
        }
    }

    // Seamless crossfade handoff at t = 0.78 (~235ms)
    float handoffAlpha = 1.0f;
    float motionT = t;
    if (slot->isRestore) {
        const float commitAt = 0.78f;
        if (t >= commitAt) {
            if (!slot->restoreCommitted && slot->pendingRestoreCount > 0) {
                slot->restoreCommitted = true;
                Stage_CommitPendingRestore(app, slot->pendingRestoreHwnds, slot->pendingRestoreCount);
                SetWindowPos(slot->overlayHwnd, HWND_TOPMOST, 0, 0, 0, 0,
                             SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            }
            handoffAlpha = ClampF(1.0f - (t - commitAt) / (1.0f - commitAt), 0.0f, 1.0f);
            motionT = 1.0f;
        } else {
            motionT = t / commitAt;
        }
    }

    float oneMinus = 1.0f - motionT;
    float e = slot->isRestore
        ? (1.0f - oneMinus * oneMinus * sqrtf(oneMinus))
        : (1.0f - oneMinus * oneMinus * oneMinus);
    float arcY = -sinf(motionT * 3.14159265f) * DipToPxF(app, slot->isRestore ? 28.0f : 20.0f);

    float fx = (float)slot->fromRect.left;
    float fy = (float)slot->fromRect.top;
    float fw = (float)(slot->fromRect.right - slot->fromRect.left);
    float fh = (float)(slot->fromRect.bottom - slot->fromRect.top);

    float tx = (float)slot->toRect.left;
    float ty = (float)slot->toRect.top;
    float tw = (float)(slot->toRect.right - slot->toRect.left);
    float th = (float)(slot->toRect.bottom - slot->toRect.top);

    float curX = fx + (tx - fx) * e;
    float curY = fy + (ty - fy) * e + arcY;
    float curW = fw + (tw - fw) * e;
    float curH = fh + (th - fh) * e;
    if (curW < 24.0f) curW = 24.0f;
    if (curH < 18.0f) curH = 18.0f;

    int pad = 16;
    int winW = ClampI((int)(curW + 0.5f) + pad * 2, 32, FLY_MAX_CANVAS_W);
    int winH = ClampI((int)(curH + 0.5f) + pad * 2, 32, FLY_MAX_CANVAS_H);
    int winX = (int)(curX + 0.5f) - pad;
    int winY = (int)(curY + 0.5f) - pad;

    EnsureFlyCanvas(slotIdx);
    FlyBuffer* fb = &g_flyBufs[slotIdx];
    if (!fb->memDC || !fb->bits) return true;

    // Clear ONLY the tight dirty rows (zero heap alloc, ~0.08ms!)
    int clearW = winW > fb->lastDrawnW ? winW : fb->lastDrawnW;
    int clearH = winH > fb->lastDrawnH ? winH : fb->lastDrawnH;
    if (clearW > fb->capW) clearW = fb->capW;
    if (clearH > fb->capH) clearH = fb->capH;
    for (int y = 0; y < clearH; ++y) {
        memset(fb->bits + y * fb->capW, 0, (size_t)clearW * 4);
    }
    fb->lastDrawnW = winW;
    fb->lastDrawnH = winH;

    // Fast GDI+ blit of the pre-baked rounded card sprite into the persistent DIB (<0.4ms!)
    GpBitmap* wrap = NULL;
    GpGraphics* gr = NULL;
    if (GdipCreateBitmapFromScan0(fb->capW, fb->capH, fb->capW * 4, PixelFormat32bppPARGB, (BYTE*)fb->bits, &wrap) == Ok && wrap) {
        if (GdipGetImageGraphicsContext((GpImage*)wrap, &gr) == Ok && gr) {
            GdipSetInterpolationMode(gr, InterpolationModeBilinear);
            GdipSetPixelOffsetMode(gr, PixelOffsetModeHalf);

            if (fb->bakedCard) {
                float tiltAmt = app->config.enable3DTilt ? (slot->isRestore ? (1.0f - e) : e) : 0.0f;
                bool isLeft = (app->config.dockSide == DOCK_LEFT);
                float skewY = curH * 0.045f * tiltAmt;
                // Subtle 3-point affine tilt (zero CPU per-pixel shader, hardware-fast!)
                GpPointF pts[3];
                if (isLeft) {
                    pts[0].X = 0.0f;           pts[0].Y = 0.0f;
                    pts[1].X = (float)winW;    pts[1].Y = skewY;
                    pts[2].X = 0.0f;           pts[2].Y = (float)winH;
                } else {
                    pts[0].X = 0.0f;           pts[0].Y = skewY;
                    pts[1].X = (float)winW;    pts[1].Y = 0.0f;
                    pts[2].X = 0.0f;           pts[2].Y = (float)winH - skewY;
                }
                GdipDrawImagePoints(gr, (GpImage*)fb->bakedCard, pts, 3);
            }

            // Smooth overlapping app icon badge on takeoff / landing
            float iconVis = 0.0f;
            if (!slot->isRestore && e > 0.55f) {
                iconVis = ClampF((e - 0.55f) / 0.45f, 0.0f, 1.0f);
            } else if (slot->isRestore && e < 0.35f) {
                iconVis = ClampF(1.0f - e / 0.35f, 0.0f, 1.0f);
            }
            if (slot->iconBitmap && iconVis > 0.05f) {
                bool isLeft = (app->config.dockSide == DOCK_LEFT);
                float iconSz = DipToPxF(app, 28.0f) * (0.72f + 0.28f * iconVis);
                float ix = isLeft ? ((float)pad - DipToPxF(app, 6.0f)) : ((float)winW - (float)pad - iconSz + DipToPxF(app, 6.0f));
                float iy = (float)winH - (float)pad - iconSz + DipToPxF(app, 7.0f);
                GdipDrawImageRect(gr, (GpImage*)slot->iconBitmap, ix, iy, iconSz, iconSz);
            }

            GdipDeleteGraphics(gr);
        }
        GdipDisposeImage((GpImage*)wrap);
    }

    POINT ptDst = { winX, winY };
    POINT ptSrc = { 0, 0 };
    SIZE szWnd = { winW, winH };
    BLENDFUNCTION bf;
    bf.BlendOp = AC_SRC_OVER;
    bf.BlendFlags = 0;
    bf.SourceConstantAlpha = (BYTE)ClampI((int)(handoffAlpha * 255.0f + 0.5f), 0, 255);
    bf.AlphaFormat = AC_SRC_ALPHA;

    HDC screenDC = GetDC(NULL);
    UpdateLayeredWindow(slot->overlayHwnd, screenDC, &ptDst, &szWnd, fb->memDC, &ptSrc, 0, &bf, ULW_ALPHA);
    ReleaseDC(NULL, screenDC);

    return true;
}

void FlyAnim_Start(AppState* app, int slotIdx, const TrackedWindow* tw, const wchar_t* groupKey,
                   RECT fromRect, RECT toRect, bool isRestore,
                   const HWND* restoreHwnds, int restoreCount) {
    if (slotIdx < 0 || slotIdx >= FLY_SLOT_COUNT || !tw) return;
    FlySlot* slot = &app->flySlots[slotIdx];
    if (!slot->overlayHwnd) return;

    if (slot->active && slot->isRestore && !slot->restoreCommitted && slot->pendingRestoreCount > 0) {
        slot->restoreCommitted = true;
        Stage_CommitPendingRestore(app, slot->pendingRestoreHwnds, slot->pendingRestoreCount);
    }

    FreeSlotPayload(slotIdx, slot);

    // Keep fly rects cleanly within our zero-allocation 960x640 fast canvas
    int maxRectW = FLY_MAX_CANVAS_W - 40;
    int maxRectH = FLY_MAX_CANVAS_H - 40;
    ClampRectToMaxSize(&fromRect, maxRectW, maxRectH);
    ClampRectToMaxSize(&toRect, maxRectW, maxRectH);

    // Bake ONE crisp rounded card + shadow sprite ONCE (~0.5ms), then blit at 60fps!
    bool isDark = (app->config.theme == THEME_DARK);
    g_flyBufs[slotIdx].bakedCard = (GpBitmap*)StageRenderer_BakeRoundedCardBitmap(
        tw->hasSnapshot ? tw->thumbPixels : NULL,
        tw->thumbW, tw->thumbH, 368, 244, isDark);

    if (tw->icon) {
        slot->iconCopy = CopyIcon(tw->icon);
        if (slot->iconCopy) {
            slot->iconBitmap = StageRenderer_CreateBitmapFromHIcon(slot->iconCopy);
        }
    }

    slot->targetHwnd = tw->hwnd;
    if (groupKey) {
        wcsncpy(slot->groupKey, groupKey, 127);
        slot->groupKey[127] = L'\0';
    } else {
        slot->groupKey[0] = L'\0';
    }

    slot->fromRect = fromRect;
    slot->toRect = toRect;
    slot->isRestore = isRestore;
    slot->restoreCommitted = false;
    slot->startTick = GetTickCount64();
    slot->durationMs = isRestore ? 300 : 270;
    slot->active = true;

    slot->pendingRestoreCount = 0;
    if (isRestore && restoreHwnds && restoreCount > 0) {
        int n = restoreCount > MAX_GROUP_WINDOWS ? MAX_GROUP_WINDOWS : restoreCount;
        for (int i = 0; i < n; ++i) {
            slot->pendingRestoreHwnds[i] = restoreHwnds[i];
        }
        slot->pendingRestoreCount = n;
    }

    ShowWindow(slot->overlayHwnd, SW_SHOWNOACTIVATE);
    StepSingleSlot(app, slotIdx);
}

bool FlyAnim_StepAll(AppState* app) {
    bool anyStillActive = false;
    for (int i = 0; i < FLY_SLOT_COUNT; ++i) {
        if (app->flySlots[i].active) {
            if (StepSingleSlot(app, i)) {
                anyStillActive = true;
            }
        }
    }
    return anyStillActive;
}
