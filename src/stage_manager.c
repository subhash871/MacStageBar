#include "app.h"
#include <psapi.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
#include <wctype.h>

typedef struct {
    AppState* app;
    TrackedWindow nextWin[MAX_TRACKED_WINDOWS];
    int nextCount;
    HWND fgHwnd;
} EnumCtx;

static bool IsCloakedWindow(HWND hwnd) {
    DWORD cloaked = 0;
    HRESULT hr = DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, &cloaked, sizeof(cloaked));
    return SUCCEEDED(hr) && (cloaked != 0);
}

static bool IsExcludedClassName(const wchar_t* cls) {
    static const wchar_t* excluded[] = {
        L"Progman",
        L"WorkerW",
        L"Shell_TrayWnd",
        L"Shell_SecondaryTrayWnd",
        L"Windows.UI.Core.CoreWindow",
        L"ApplicationManager_ImmersiveShellWindow",
        L"MultitaskingViewFrame",
        L"ForegroundStaging",
        L"TaskListThumbnailWnd",
        L"NotifyIconOverflowWindow",
        L"TopLevelWindowForOverflowXamlIsland",
        L"MacStageBarClass",
        NULL
    };
    for (int i = 0; excluded[i] != NULL; ++i) {
        if (_wcsicmp(cls, excluded[i]) == 0) return true;
    }
    return false;
}

static bool IsStageCandidate(HWND hwnd, HWND selfHwnd) {
    if (!hwnd || hwnd == selfHwnd) return false;
    if (!IsWindowVisible(hwnd)) return false;
    if (IsCloakedWindow(hwnd)) return false;

    LONG_PTR exStyle = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
    if (exStyle & WS_EX_NOACTIVATE) return false;

    bool isAppWindow = (exStyle & WS_EX_APPWINDOW) != 0;
    if ((exStyle & WS_EX_TOOLWINDOW) && !isAppWindow) return false;

    HWND owner = GetWindow(hwnd, GW_OWNER);
    if (owner != NULL && !isAppWindow) return false;

    wchar_t cls[128] = {0};
    GetClassNameW(hwnd, cls, 128);
    if (IsExcludedClassName(cls)) return false;

    if (GetWindowTextLengthW(hwnd) <= 0) return false;

    if (!IsIconic(hwnd)) {
        RECT r = {0};
        if (GetWindowRect(hwnd, &r)) {
            if ((r.right - r.left) < 60 || (r.bottom - r.top) < 40) return false;
        }
    }
    return true;
}

static void ExtractProcessInfo(HWND hwnd, DWORD* outPid, wchar_t* outAppName, size_t appLen,
                               wchar_t* outExeKey, size_t keyLen, wchar_t* outExePath, size_t pathLen) {
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    *outPid = pid;
    outAppName[0] = L'\0';
    outExeKey[0] = L'\0';
    outExePath[0] = L'\0';

    if (pid == 0) return;

    HANDLE hProc = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!hProc) return;

    DWORD len = (DWORD)pathLen;
    if (QueryFullProcessImageNameW(hProc, 0, outExePath, &len)) {
        const wchar_t* base = wcsrchr(outExePath, L'\\');
        base = base ? (base + 1) : outExePath;

        wcsncpy(outAppName, base, appLen - 1);
        outAppName[appLen - 1] = L'\0';
        wchar_t* dot = wcsrchr(outAppName, L'.');
        if (dot && _wcsicmp(dot, L".exe") == 0) *dot = L'\0';

        // Lowercase key for reliable app grouping
        size_t i = 0;
        for (; outAppName[i] && i + 1 < keyLen; ++i) {
            outExeKey[i] = (wchar_t)towlower(outAppName[i]);
        }
        outExeKey[i] = L'\0';

        // Capitalize display name cleanly
        if (outAppName[0] >= L'a' && outAppName[0] <= L'z') {
            outAppName[0] = (wchar_t)(outAppName[0] - L'a' + L'A');
        }
    }
    CloseHandle(hProc);
}

static HICON FetchWindowIcon(HWND hwnd, const wchar_t* exePath) {
    HICON hIcon = NULL;
    DWORD_PTR res = 0;

    if (SendMessageTimeoutW(hwnd, WM_GETICON, ICON_BIG, 0, SMTO_ABORTIFHUNG | SMTO_BLOCK, 35, &res) && res) {
        hIcon = (HICON)res;
    }
    if (!hIcon && SendMessageTimeoutW(hwnd, WM_GETICON, ICON_SMALL2, 0, SMTO_ABORTIFHUNG | SMTO_BLOCK, 35, &res) && res) {
        hIcon = (HICON)res;
    }
    if (!hIcon) hIcon = (HICON)GetClassLongPtrW(hwnd, GCLP_HICON);
    if (!hIcon) hIcon = (HICON)GetClassLongPtrW(hwnd, GCLP_HICONSM);

    if (hIcon) return CopyIcon(hIcon);

    if (exePath && exePath[0]) {
        SHFILEINFOW sfi;
        memset(&sfi, 0, sizeof(sfi));
        if (SHGetFileInfoW(exePath, 0, &sfi, sizeof(sfi), SHGFI_ICON | SHGFI_LARGEICON) && sfi.hIcon) {
            return sfi.hIcon;
        }
    }
    return CopyIcon(LoadIconW(NULL, IDI_APPLICATION));
}

// ------------------------------------------------------------------
// Background Async Snapshot Worker (prevents PrintWindow UI freezes!)
// ------------------------------------------------------------------
#define CAP_QUEUE_MAX 24

typedef struct {
    HWND hwnd;
    DWORD* pixels;
    int w;
    int h;
    ULONGLONG tick;
} CaptureResult;

static CRITICAL_SECTION g_capLock;
static bool g_capLockInit = false;
static HANDLE g_capEvent = NULL;
static HANDLE g_capThread = NULL;
static volatile LONG g_capStop = 0;
static HWND g_notifyHwnd = NULL;

static HWND g_reqQueue[CAP_QUEUE_MAX];
static int g_reqCount = 0;

static CaptureResult g_resQueue[CAP_QUEUE_MAX];
static int g_resCount = 0;

static bool CaptureHwndToPixels(HWND hwnd, DWORD** outPixels, int* outW, int* outH) {
    if (!hwnd || !IsWindow(hwnd) || IsIconic(hwnd) || !IsWindowVisible(hwnd)) return false;

    RECT winRect = {0};
    if (!GetWindowRect(hwnd, &winRect)) return false;
    int fullW = winRect.right - winRect.left;
    int fullH = winRect.bottom - winRect.top;
    if (fullW < 40 || fullH < 30) return false;

    RECT extRect = winRect;
    DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, &extRect, sizeof(extRect));
    int trimL = extRect.left - winRect.left;
    int trimT = extRect.top - winRect.top;
    int trimR = winRect.right - extRect.right;
    int trimB = winRect.bottom - extRect.bottom;
    if (trimL < 0 || trimL > fullW / 4) trimL = 0;
    if (trimT < 0 || trimT > fullH / 4) trimT = 0;
    if (trimR < 0 || trimR > fullW / 4) trimR = 0;
    if (trimB < 0 || trimB > fullH / 4) trimB = 0;

    int cropW = fullW - trimL - trimR;
    int cropH = fullH - trimT - trimB;
    if (cropW < 32 || cropH < 24) {
        trimL = trimT = 0;
        cropW = fullW;
        cropH = fullH;
    }

    double scaleX = (double)THUMB_CAP_W / (double)cropW;
    double scaleY = (double)THUMB_CAP_H / (double)cropH;
    double fit = (scaleX < scaleY) ? scaleX : scaleY;
    if (fit > 1.0) fit = 1.0;
    int dstW = (int)(cropW * fit + 0.5);
    int dstH = (int)(cropH * fit + 0.5);
    if (dstW < 32) dstW = 32;
    if (dstH < 24) dstH = 24;

    HDC screenDC = GetDC(NULL);
    if (!screenDC) return false;

    HDC srcDC = CreateCompatibleDC(screenDC);
    HBITMAP srcBmp = CreateCompatibleBitmap(screenDC, fullW, fullH);
    HBITMAP oldSrc = (HBITMAP)SelectObject(srcDC, srcBmp);

    BOOL ok = PrintWindow(hwnd, srcDC, PW_RENDERFULLCONTENT);
    if (!ok) ok = PrintWindow(hwnd, srcDC, 0);

    bool success = false;
    if (ok) {
        BITMAPINFO bmi;
        memset(&bmi, 0, sizeof(bmi));
        bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        bmi.bmiHeader.biWidth = dstW;
        bmi.bmiHeader.biHeight = -dstH;
        bmi.bmiHeader.biPlanes = 1;
        bmi.bmiHeader.biBitCount = 32;
        bmi.bmiHeader.biCompression = BI_RGB;

        void* dstBits = NULL;
        HDC dstDC = CreateCompatibleDC(screenDC);
        HBITMAP dstBmp = CreateDIBSection(screenDC, &bmi, DIB_RGB_COLORS, &dstBits, NULL, 0);
        if (dstDC && dstBmp && dstBits) {
            HBITMAP oldDst = (HBITMAP)SelectObject(dstDC, dstBmp);
            SetStretchBltMode(dstDC, HALFTONE);
            SetBrushOrgEx(dstDC, 0, 0, NULL);
            StretchBlt(dstDC, 0, 0, dstW, dstH, srcDC, trimL, trimT, cropW, cropH, SRCCOPY);

            DWORD* px = (DWORD*)dstBits;
            int total = dstW * dstH;
            int nonZero = 0;
            int step = total > 400 ? (total / 400) : 1;
            for (int i = 0; i < total; i += step) {
                if ((px[i] & 0x00FFFFFF) != 0) {
                    nonZero++;
                    if (nonZero > 4) break;
                }
            }
            if (nonZero > 4) {
                DWORD* buf = (DWORD*)HeapAlloc(GetProcessHeap(), 0, (SIZE_T)total * 4);
                if (buf) {
                    for (int i = 0; i < total; ++i) buf[i] = px[i] | 0xFF000000;
                    *outPixels = buf;
                    *outW = dstW;
                    *outH = dstH;
                    success = true;
                }
            }
            SelectObject(dstDC, oldDst);
        }
        if (dstBmp) DeleteObject(dstBmp);
        if (dstDC) DeleteDC(dstDC);
    }

    SelectObject(srcDC, oldSrc);
    DeleteObject(srcBmp);
    DeleteDC(srcDC);
    ReleaseDC(NULL, screenDC);
    return success;
}

static DWORD WINAPI CaptureWorkerProc(LPVOID param) {
    (void)param;
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);

    while (!InterlockedCompareExchange(&g_capStop, 0, 0)) {
        HWND target = NULL;
        EnterCriticalSection(&g_capLock);
        if (g_reqCount > 0) {
            target = g_reqQueue[0];
            memmove(&g_reqQueue[0], &g_reqQueue[1], sizeof(HWND) * (g_reqCount - 1));
            g_reqCount--;
        }
        LeaveCriticalSection(&g_capLock);

        if (!target) {
            WaitForSingleObject(g_capEvent, 250);
            continue;
        }

        DWORD* pix = NULL;
        int w = 0, h = 0;
        if (CaptureHwndToPixels(target, &pix, &w, &h) && pix) {
            bool posted = false;
            EnterCriticalSection(&g_capLock);
            // Replace existing pending result for same HWND or append
            int slot = -1;
            for (int i = 0; i < g_resCount; ++i) {
                if (g_resQueue[i].hwnd == target) { slot = i; break; }
            }
            if (slot >= 0) {
                if (g_resQueue[slot].pixels) HeapFree(GetProcessHeap(), 0, g_resQueue[slot].pixels);
                g_resQueue[slot].pixels = pix;
                g_resQueue[slot].w = w;
                g_resQueue[slot].h = h;
                g_resQueue[slot].tick = GetTickCount64();
                posted = true;
            } else if (g_resCount < CAP_QUEUE_MAX) {
                g_resQueue[g_resCount].hwnd = target;
                g_resQueue[g_resCount].pixels = pix;
                g_resQueue[g_resCount].w = w;
                g_resQueue[g_resCount].h = h;
                g_resQueue[g_resCount].tick = GetTickCount64();
                g_resCount++;
                posted = true;
            } else {
                HeapFree(GetProcessHeap(), 0, pix);
            }
            LeaveCriticalSection(&g_capLock);

            if (posted && g_notifyHwnd) {
                PostMessageW(g_notifyHwnd, WM_MSB_SNAPSHOT_READY, 0, 0);
            }
        }
    }
    return 0;
}

void Stage_WorkerInit(AppState* app) {
    if (!g_capLockInit) {
        InitializeCriticalSection(&g_capLock);
        g_capLockInit = true;
    }
    g_notifyHwnd = app->hwnd;
    InterlockedExchange(&g_capStop, 0);
    g_reqCount = 0;
    g_resCount = 0;
    g_capEvent = CreateEventW(NULL, FALSE, FALSE, NULL);
    g_capThread = CreateThread(NULL, 0, CaptureWorkerProc, NULL, 0, NULL);
}

void Stage_WorkerShutdown(void) {
    InterlockedExchange(&g_capStop, 1);
    if (g_capEvent) SetEvent(g_capEvent);
    if (g_capThread) {
        WaitForSingleObject(g_capThread, 1200);
        CloseHandle(g_capThread);
        g_capThread = NULL;
    }
    if (g_capEvent) {
        CloseHandle(g_capEvent);
        g_capEvent = NULL;
    }
    if (g_capLockInit) {
        EnterCriticalSection(&g_capLock);
        for (int i = 0; i < g_resCount; ++i) {
            if (g_resQueue[i].pixels) HeapFree(GetProcessHeap(), 0, g_resQueue[i].pixels);
        }
        g_resCount = 0;
        g_reqCount = 0;
        LeaveCriticalSection(&g_capLock);
        DeleteCriticalSection(&g_capLock);
        g_capLockInit = false;
    }
    g_notifyHwnd = NULL;
}

void Stage_RequestAsyncCapture(HWND hwnd) {
    if (!hwnd || !g_capLockInit || !g_capEvent) return;
    EnterCriticalSection(&g_capLock);
    bool exists = false;
    for (int i = 0; i < g_reqCount; ++i) {
        if (g_reqQueue[i] == hwnd) { exists = true; break; }
    }
    if (!exists && g_reqCount < CAP_QUEUE_MAX) {
        g_reqQueue[g_reqCount++] = hwnd;
    }
    LeaveCriticalSection(&g_capLock);
    SetEvent(g_capEvent);
}

bool Stage_ApplyReadySnapshot(AppState* app) {
    if (!g_capLockInit) return false;
    CaptureResult local[CAP_QUEUE_MAX];
    int n = 0;
    EnterCriticalSection(&g_capLock);
    if (g_resCount > 0) {
        n = g_resCount;
        memcpy(local, g_resQueue, sizeof(CaptureResult) * n);
        g_resCount = 0;
    }
    LeaveCriticalSection(&g_capLock);

    bool updated = false;
    for (int k = 0; k < n; ++k) {
        bool consumed = false;
        for (int i = 0; i < app->windowCount; ++i) {
            TrackedWindow* tw = &app->windows[i];
            if (tw->hwnd == local[k].hwnd) {
                if (tw->thumbPixels) HeapFree(GetProcessHeap(), 0, tw->thumbPixels);
                tw->thumbPixels = local[k].pixels;
                tw->thumbW = local[k].w;
                tw->thumbH = local[k].h;
                tw->hasSnapshot = true;
                tw->lastCaptureTick = local[k].tick;
                tw->bakedDirty = true;
                consumed = true;
                updated = true;
                break;
            }
        }
        if (!consumed && local[k].pixels) {
            HeapFree(GetProcessHeap(), 0, local[k].pixels);
        }
    }
    return updated;
}

void Stage_UpdateSingleWindowTitle(AppState* app, HWND hwnd) {
    if (!hwnd) return;
    for (int i = 0; i < app->windowCount; ++i) {
        if (app->windows[i].hwnd == hwnd) {
            wchar_t newTitle[256] = {0};
            GetWindowTextW(hwnd, newTitle, 256);
            if (newTitle[0] && wcscmp(app->windows[i].title, newTitle) != 0) {
                wcsncpy(app->windows[i].title, newTitle, 255);
                app->windows[i].title[255] = L'\0';
                for (int g = 0; g < app->groupCount; ++g) {
                    if (app->groups[g].windowCount > 0 && app->groups[g].windowIndices[0] == i) {
                        wcsncpy(app->groups[g].displayTitle, newTitle, 255);
                        app->groups[g].displayTitle[255] = L'\0';
                    }
                }
            }
            return;
        }
    }
}

void Stage_CaptureWindowSnapshot(TrackedWindow* tw) {
    if (!tw || !IsWindow(tw->hwnd) || IsIconic(tw->hwnd) || !IsWindowVisible(tw->hwnd)) return;
    DWORD* pix = NULL;
    int w = 0, h = 0;
    if (CaptureHwndToPixels(tw->hwnd, &pix, &w, &h) && pix) {
        if (tw->thumbPixels) HeapFree(GetProcessHeap(), 0, tw->thumbPixels);
        tw->thumbPixels = pix;
        tw->thumbW = w;
        tw->thumbH = h;
        tw->hasSnapshot = true;
        tw->lastCaptureTick = GetTickCount64();
        tw->bakedDirty = true;
    }
}

void Stage_CaptureNextLiveWindow(AppState* app) {
    if (app->windowCount <= 0) return;

    ULONGLONG now = GetTickCount64();
    // Always prioritize keeping the active window's snapshot fresh off-thread so
    // minimizing/switching has a crisp frame ready with 0ms UI stall!
    for (int step = 0; step < app->windowCount; ++step) {
        int idx = (app->roundRobinCaptureIdx + step) % app->windowCount;
        TrackedWindow* tw = &app->windows[idx];
        if (!tw->isMinimized && IsWindow(tw->hwnd) &&
            (!tw->hasSnapshot || (now - tw->lastCaptureTick) > 1800)) {
            Stage_RequestAsyncCapture(tw->hwnd);
            app->roundRobinCaptureIdx = (idx + 1) % app->windowCount;
            return;
        }
    }
}

static int FindExistingWindow(const AppState* app, HWND hwnd) {
    for (int i = 0; i < app->windowCount; ++i) {
        if (app->windows[i].hwnd == hwnd) return i;
    }
    return -1;
}

static bool QueryVisibleWindowBounds(HWND hwnd, RECT* outRect) {
    if (!hwnd || !IsWindow(hwnd) || IsIconic(hwnd)) return false;
    RECT r = {0};
    if (SUCCEEDED(DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, &r, sizeof(r)))) {
        if ((r.right - r.left) >= 60 && (r.bottom - r.top) >= 40) {
            *outRect = r;
            return true;
        }
    }
    if (GetWindowRect(hwnd, &r) && (r.right - r.left) >= 60 && (r.bottom - r.top) >= 40) {
        *outRect = r;
        return true;
    }
    return false;
}

void Stage_UpdateWindowScreenRect(AppState* app, HWND hwnd) {
    if (!hwnd || IsIconic(hwnd)) return;
    RECT r = {0};
    if (!QueryVisibleWindowBounds(hwnd, &r)) return;
    for (int i = 0; i < app->windowCount; ++i) {
        if (app->windows[i].hwnd == hwnd) {
            app->windows[i].lastScreenRect = r;
            app->windows[i].hasScreenRect = true;
            return;
        }
    }
}

static BOOL CALLBACK EnumStageWindowsProc(HWND hwnd, LPARAM lParam) {
    EnumCtx* ctx = (EnumCtx*)lParam;
    if (ctx->nextCount >= MAX_TRACKED_WINDOWS) return FALSE;
    if (!IsStageCandidate(hwnd, ctx->app->hwnd)) return TRUE;

    TrackedWindow* tw = &ctx->nextWin[ctx->nextCount];
    memset(tw, 0, sizeof(TrackedWindow));
    tw->hwnd = hwnd;
    tw->isMinimized = IsIconic(hwnd) ? true : false;
    tw->isActive = (hwnd == ctx->fgHwnd);
    GetWindowTextW(hwnd, tw->title, 256);

    int oldIdx = FindExistingWindow(ctx->app, hwnd);
    if (oldIdx >= 0) {
        TrackedWindow* old = &ctx->app->windows[oldIdx];
        tw->pid = old->pid;
        wcsncpy(tw->appName, old->appName, 128);
        wcsncpy(tw->exeKey, old->exeKey, 128);
        tw->icon = old->icon;
        tw->gdipIconBitmap = old->gdipIconBitmap;
        tw->customStageId = old->customStageId;
        tw->thumbPixels = old->thumbPixels;
        tw->thumbW = old->thumbW;
        tw->thumbH = old->thumbH;
        tw->hasSnapshot = old->hasSnapshot;
        tw->lastCaptureTick = old->lastCaptureTick;
        tw->bakedCardBitmap = old->bakedCardBitmap;
        tw->bakedW = old->bakedW;
        tw->bakedH = old->bakedH;
        tw->bakedTheme = old->bakedTheme;
        tw->bakedTilt = old->bakedTilt;
        tw->bakedDockSide = old->bakedDockSide;
        tw->bakedHadSnap = old->bakedHadSnap;
        tw->bakedDirty = old->bakedDirty;
        tw->lastScreenRect = old->lastScreenRect;
        tw->hasScreenRect = old->hasScreenRect;
        tw->lastTuckedTick = old->lastTuckedTick;

        // Transfer ownership
        old->icon = NULL;
        old->gdipIconBitmap = NULL;
        old->thumbPixels = NULL;
        old->bakedCardBitmap = NULL;
    } else {
        wchar_t exePath[MAX_PATH] = {0};
        ExtractProcessInfo(hwnd, &tw->pid, tw->appName, 128, tw->exeKey, 128, exePath, MAX_PATH);
        if (!tw->appName[0]) wcsncpy(tw->appName, L"App", 128);
        if (!tw->exeKey[0]) swprintf(tw->exeKey, 128, L"hwnd_%p", (void*)hwnd);

        tw->icon = FetchWindowIcon(hwnd, exePath);
        if (tw->icon) {
            tw->gdipIconBitmap = StageRenderer_CreateBitmapFromHIcon(tw->icon);
        }
        tw->bakedDirty = true;
        // Request non-blocking async snapshot capture on worker thread (0ms UI stall!)
        if (!tw->isMinimized) {
            Stage_RequestAsyncCapture(hwnd);
        }
    }

    // Keep last visible screen rectangle fresh for smooth minimize-to-stage fly animation!
    if (!tw->isMinimized) {
        RECT vr = {0};
        if (QueryVisibleWindowBounds(hwnd, &vr)) {
            tw->lastScreenRect = vr;
            tw->hasScreenRect = true;
        }
    }

    ctx->nextCount++;
    return TRUE;
}

static void BuildStageGroups(AppState* app) {
    StageGroup prevGroups[MAX_STAGE_GROUPS];
    int prevCount = app->groupCount;
    memcpy(prevGroups, app->groups, sizeof(StageGroup) * prevCount);

    StageGroup allGroups[MAX_STAGE_GROUPS];
    int allCount = 0;
    memset(allGroups, 0, sizeof(allGroups));

    for (int i = 0; i < app->windowCount; ++i) {
        TrackedWindow* tw = &app->windows[i];
        wchar_t key[128];
        if (tw->customStageId > 0) {
            swprintf(key, 128, L"stage_%d", tw->customStageId);
        } else if (tw->customStageId < 0) {
            // Explicitly separated by user into its own independent Stage card
            swprintf(key, 128, L"split_%p", (void*)tw->hwnd);
        } else if (app->config.groupByApp) {
            swprintf(key, 128, L"app_%ls", tw->exeKey);
        } else {
            swprintf(key, 128, L"win_%p", (void*)tw->hwnd);
        }

        int found = -1;
        for (int g = 0; g < allCount; ++g) {
            if (wcscmp(allGroups[g].groupKey, key) == 0) {
                found = g;
                break;
            }
        }

        if (found < 0) {
            if (allCount >= MAX_STAGE_GROUPS) continue;
            found = allCount++;
            StageGroup* sg = &allGroups[found];
            wcsncpy(sg->groupKey, key, 128);
            wcsncpy(sg->displayTitle, tw->title, 256);
            wcsncpy(sg->appName, tw->appName, 128);
            sg->allMinimized = true;
        }

        StageGroup* sg = &allGroups[found];
        if (sg->windowCount < MAX_GROUP_WINDOWS) {
            sg->windowIndices[sg->windowCount++] = i;
        }
        if (tw->isActive) {
            sg->isActiveGroup = true;
        }
        if (!tw->isMinimized) {
            sg->allMinimized = false;
        }
        if (tw->lastTuckedTick > sg->lastTuckedTick) {
            sg->lastTuckedTick = tw->lastTuckedTick;
        }
    }

    // Filter out the Active Stage Group from the left floating strip (authentic macOS Stage Manager!)
    // unless user disabled hideActiveInStrip or all windows in that group are minimized.
    int outCount = 0;
    for (int g = 0; g < allCount; ++g) {
        StageGroup* sg = &allGroups[g];
        if (app->config.hideActiveInStrip && sg->isActiveGroup && !sg->allMinimized) {
            continue;
        }
        // Carry over smooth animation state from previous group with matching key
        for (int p = 0; p < prevCount; ++p) {
            if (wcscmp(prevGroups[p].groupKey, sg->groupKey) == 0) {
                sg->hoverAnim = prevGroups[p].hoverAnim;
                sg->curY = prevGroups[p].curY;
                sg->curYInit = prevGroups[p].curYInit;
                break;
            }
        }
        app->groups[outCount++] = *sg;
    }

    // Stable insertion sort by lastTuckedTick descending so newly minimized / tucked windows
    // naturally land at the TOP slot of the Stage Manager strip (just like macOS!)
    for (int i = 1; i < outCount; ++i) {
        StageGroup keyItem = app->groups[i];
        int j = i - 1;
        while (j >= 0 && app->groups[j].lastTuckedTick < keyItem.lastTuckedTick) {
            app->groups[j + 1] = app->groups[j];
            j--;
        }
        app->groups[j + 1] = keyItem;
    }

    app->groupCount = outCount;

    if (app->hoverHit.groupIndex >= app->groupCount) {
        app->hoverHit.zone = HIT_NONE;
        app->hoverHit.groupIndex = -1;
    }
}

void Stage_Refresh(AppState* app) {
    HWND fg = GetForegroundWindow();
    if (fg && fg != app->hwnd && IsStageCandidate(fg, app->hwnd)) {
        app->lastActiveAppHwnd = fg;
    } else if (!IsWindow(app->lastActiveAppHwnd) || IsIconic(app->lastActiveAppHwnd)) {
        app->lastActiveAppHwnd = NULL;
    }

    EnumCtx ctx;
    memset(&ctx, 0, sizeof(ctx));
    ctx.app = app;
    ctx.fgHwnd = app->lastActiveAppHwnd;

    EnumWindows(EnumStageWindowsProc, (LPARAM)&ctx);

    // Free old resources not transferred
    for (int i = 0; i < app->windowCount; ++i) {
        if (app->windows[i].gdipIconBitmap) StageRenderer_DestroyBitmap(app->windows[i].gdipIconBitmap);
        if (app->windows[i].bakedCardBitmap) StageRenderer_DestroyBitmap(app->windows[i].bakedCardBitmap);
        if (app->windows[i].icon) DestroyIcon(app->windows[i].icon);
        if (app->windows[i].thumbPixels) HeapFree(GetProcessHeap(), 0, app->windows[i].thumbPixels);
    }

    memcpy(app->windows, ctx.nextWin, sizeof(TrackedWindow) * ctx.nextCount);
    app->windowCount = ctx.nextCount;

    // Queue non-blocking async snapshot refresh for active window (never blocks UI thread!)
    for (int i = 0; i < app->windowCount; ++i) {
        if (app->windows[i].isActive && !app->windows[i].isMinimized) {
            ULONGLONG now = GetTickCount64();
            if (!app->windows[i].hasSnapshot || (now - app->windows[i].lastCaptureTick) > 1400) {
                Stage_RequestAsyncCapture(app->windows[i].hwnd);
            }
        }
    }

    BuildStageGroups(app);
}

void Stage_FreeAll(AppState* app) {
    for (int i = 0; i < app->windowCount; ++i) {
        if (app->windows[i].gdipIconBitmap) {
            StageRenderer_DestroyBitmap(app->windows[i].gdipIconBitmap);
            app->windows[i].gdipIconBitmap = NULL;
        }
        if (app->windows[i].bakedCardBitmap) {
            StageRenderer_DestroyBitmap(app->windows[i].bakedCardBitmap);
            app->windows[i].bakedCardBitmap = NULL;
        }
        if (app->windows[i].icon) {
            DestroyIcon(app->windows[i].icon);
            app->windows[i].icon = NULL;
        }
        if (app->windows[i].thumbPixels) {
            HeapFree(GetProcessHeap(), 0, app->windows[i].thumbPixels);
            app->windows[i].thumbPixels = NULL;
        }
    }
    app->windowCount = 0;
    app->groupCount = 0;
}

static void ForceForegroundWindow(HWND target) {
    if (!IsWindow(target)) return;
    if (IsIconic(target)) {
        ShowWindow(target, SW_RESTORE);
    }

    HWND fg = GetForegroundWindow();
    if (fg == target) {
        BringWindowToTop(target);
        return;
    }

    DWORD curTid = GetCurrentThreadId();
    DWORD fgTid = fg ? GetWindowThreadProcessId(fg, NULL) : 0;
    DWORD targetTid = GetWindowThreadProcessId(target, NULL);

    bool attFg = (fgTid && fgTid != curTid) ? (AttachThreadInput(curTid, fgTid, TRUE) != 0) : false;
    bool attTg = (targetTid && targetTid != curTid && targetTid != fgTid) ? (AttachThreadInput(curTid, targetTid, TRUE) != 0) : false;

    BringWindowToTop(target);
    ShowWindow(target, SW_SHOW);
    SetForegroundWindow(target);

    if (attTg) AttachThreadInput(curTid, targetTid, FALSE);
    if (attFg) AttachThreadInput(curTid, fgTid, FALSE);

    if (GetForegroundWindow() != target) {
        INPUT alt[2];
        memset(alt, 0, sizeof(alt));
        alt[0].type = INPUT_KEYBOARD; alt[0].ki.wVk = VK_MENU;
        alt[1].type = INPUT_KEYBOARD; alt[1].ki.wVk = VK_MENU; alt[1].ki.dwFlags = KEYEVENTF_KEYUP;
        SendInput(2, alt, sizeof(INPUT));
        SetForegroundWindow(target);
    }
}

static bool IsWindowInGroup(const StageGroup* sg, int winIdx) {
    for (int i = 0; i < sg->windowCount; ++i) {
        if (sg->windowIndices[i] == winIdx) return true;
    }
    return false;
}

static bool ResolveWindowDesktopRect(const AppState* app, const TrackedWindow* tw, HWND hwnd, RECT* outRect) {
    if (tw && tw->hasScreenRect &&
        (tw->lastScreenRect.right - tw->lastScreenRect.left) >= 60 &&
        (tw->lastScreenRect.bottom - tw->lastScreenRect.top) >= 40) {
        *outRect = tw->lastScreenRect;
        return true;
    }
    if (QueryVisibleWindowBounds(hwnd, outRect)) {
        return true;
    }
    WINDOWPLACEMENT wp;
    memset(&wp, 0, sizeof(wp));
    wp.length = sizeof(wp);
    if (GetWindowPlacement(hwnd, &wp)) {
        if (wp.flags & WPF_RESTORETOMAXIMIZED) {
            *outRect = app->workArea;
            return true;
        }
        if ((wp.rcNormalPosition.right - wp.rcNormalPosition.left) >= 60 &&
            (wp.rcNormalPosition.bottom - wp.rcNormalPosition.top) >= 40) {
            *outRect = wp.rcNormalPosition;
            return true;
        }
    }
    int waW = app->workArea.right - app->workArea.left;
    int waH = app->workArea.bottom - app->workArea.top;
    outRect->left = app->workArea.left + waW / 5;
    outRect->top = app->workArea.top + waH / 8;
    outRect->right = app->workArea.right - waW / 8;
    outRect->bottom = app->workArea.bottom - waH / 8;
    return true;
}

void Stage_CommitPendingRestore(AppState* app, const HWND* hwnds, int count) {
    if (!hwnds || count <= 0) return;

    // Restore back-to-front so primary window (index 0) finishes on top
    for (int i = count - 1; i >= 0; --i) {
        HWND h = hwnds[i];
        if (IsWindow(h)) {
            if (IsIconic(h)) ShowWindow(h, SW_RESTORE);
            BringWindowToTop(h);
        }
    }
    if (IsWindow(hwnds[0])) {
        ForceForegroundWindow(hwnds[0]);
        app->lastActiveAppHwnd = hwnds[0];
    }
    for (int i = 0; i < app->windowCount; ++i) {
        for (int k = 0; k < count; ++k) {
            if (app->windows[i].hwnd == hwnds[k]) {
                app->windows[i].isMinimized = false;
                app->windows[i].isActive = (k == 0);
            }
        }
    }
}

void Stage_SwitchToGroup(AppState* app, int groupIndex) {
    if (groupIndex < 0 || groupIndex >= app->groupCount) return;
    StageGroup target = app->groups[groupIndex];
    if (target.windowCount <= 0) return;

    int primaryIdx = target.windowIndices[0];
    if (primaryIdx < 0 || primaryIdx >= app->windowCount) return;

    // Capture the clicked card's exact screen coordinates BEFORE modifying layout!
    int stripX = (app->config.dockSide == DOCK_LEFT)
        ? app->workArea.left : (app->workArea.right - app->stripWidth);
    RECT cardFromRect = {
        stripX + target.cardBounds.left,
        app->stripY + target.cardBounds.top,
        stripX + target.cardBounds.right,
        app->stripY + target.cardBounds.bottom
    };

    HWND restoreHwnds[MAX_GROUP_WINDOWS];
    int restoreCount = 0;
    for (int i = 0; i < target.windowCount && restoreCount < MAX_GROUP_WINDOWS; ++i) {
        int wIdx = target.windowIndices[i];
        if (wIdx >= 0 && wIdx < app->windowCount && IsWindow(app->windows[wIdx].hwnd)) {
            restoreHwnds[restoreCount++] = app->windows[wIdx].hwnd;
        }
    }
    if (restoreCount <= 0) return;

    RECT restoreToRect = {0};
    ResolveWindowDesktopRect(app, &app->windows[primaryIdx], restoreHwnds[0], &restoreToRect);

    // 1. Snapshot ALL currently visible outgoing windows BEFORE minimizing them!
    int outgoingPrimaryIdx = -1;
    RECT outgoingFromRect = {0};
    ULONGLONG now = GetTickCount64();

    if (app->config.stageFocusMode) {
        for (int i = 0; i < app->windowCount; ++i) {
            if (!IsWindowInGroup(&target, i) && !app->windows[i].isMinimized) {
                // Only do a fallback capture if async worker hasn't captured this window yet!
                if (!app->windows[i].hasSnapshot) {
                    Stage_CaptureWindowSnapshot(&app->windows[i]);
                }
                RECT vr = {0};
                if (QueryVisibleWindowBounds(app->windows[i].hwnd, &vr)) {
                    app->windows[i].lastScreenRect = vr;
                    app->windows[i].hasScreenRect = true;
                }
                if (outgoingPrimaryIdx < 0 || app->windows[i].isActive) {
                    outgoingPrimaryIdx = i;
                    outgoingFromRect = app->windows[i].lastScreenRect;
                }
                app->windows[i].lastTuckedTick = now;
            }
        }
    }

    // 2. Launch smooth Strip -> Screen fly-out animation!
    //    Real windows restore seamlessly underneath right at touchdown (t=0.78) with zero flash!
    FlyAnim_Start(app, FLY_SLOT_RESTORE, &app->windows[primaryIdx], target.groupKey,
                  cardFromRect, restoreToRect, true, restoreHwnds, restoreCount);

    // Update optimistic active state so the clicked card leaves the strip immediately
    app->lastActiveAppHwnd = restoreHwnds[0];
    for (int i = 0; i < app->windowCount; ++i) {
        bool inTarget = IsWindowInGroup(&target, i);
        app->windows[i].isActive = (app->windows[i].hwnd == restoreHwnds[0]);
        if (inTarget) {
            app->windows[i].isMinimized = false;
        }
    }

    // 3. Simultaneously tuck outgoing windows off-stage with matching Screen -> Strip fly-in animation!
    if (app->config.stageFocusMode) {
        HWND outgoingHwnd = (outgoingPrimaryIdx >= 0) ? app->windows[outgoingPrimaryIdx].hwnd : NULL;
        for (int i = 0; i < app->windowCount; ++i) {
            if (!IsWindowInGroup(&target, i)) {
                HWND other = app->windows[i].hwnd;
                if (IsWindow(other) && !IsIconic(other)) {
                    app->windows[i].isMinimized = true;
                    app->windows[i].isActive = false;
                    ShowWindowAsync(other, SW_MINIMIZE);
                }
            }
        }

        BuildStageGroups(app);
        StageRenderer_UpdateLayout(app);

        if (outgoingHwnd && outgoingPrimaryIdx >= 0) {
            for (int g = 0; g < app->groupCount; ++g) {
                for (int k = 0; k < app->groups[g].windowCount; ++k) {
                    if (app->groups[g].windowIndices[k] == outgoingPrimaryIdx) {
                        RECT cb = app->groups[g].cardBounds;
                        RECT toRect = {
                            stripX + cb.left,
                            app->stripY + cb.top,
                            stripX + cb.right,
                            app->stripY + cb.bottom
                        };
                        if (outgoingFromRect.right > outgoingFromRect.left + 40) {
                            FlyAnim_Start(app, FLY_SLOT_MINIMIZE, &app->windows[outgoingPrimaryIdx],
                                          app->groups[g].groupKey, outgoingFromRect, toRect,
                                          false, NULL, 0);
                        }
                        g = app->groupCount;
                        break;
                    }
                }
            }
        }
    } else {
        BuildStageGroups(app);
        StageRenderer_UpdateLayout(app);
    }
}

void Stage_OnWindowMinimized(AppState* app, HWND minimizedHwnd) {
    if (!minimizedHwnd || minimizedHwnd == app->hwnd || app->paused) return;

    // Avoid duplicate trigger if we ALREADY launched a fly-in animation for this exact HWND
    const FlySlot* minSlot = &app->flySlots[FLY_SLOT_MINIMIZE];
    if (minSlot->active && minSlot->targetHwnd == minimizedHwnd &&
        (GetTickCount64() - minSlot->startTick) < 350) {
        return;
    }

    int idx = FindExistingWindow(app, minimizedHwnd);
    if (idx < 0) {
        Stage_Refresh(app);
        idx = FindExistingWindow(app, minimizedHwnd);
        if (idx < 0) return;
    }

    TrackedWindow* tw = &app->windows[idx];

    RECT fromRect = {0};
    ResolveWindowDesktopRect(app, tw, minimizedHwnd, &fromRect);
    // Use already-cached async snapshot for 0ms instant fly launch; only fallback if never captured!
    if (!tw->hasSnapshot && !IsIconic(minimizedHwnd) && IsWindowVisible(minimizedHwnd)) {
        Stage_CaptureWindowSnapshot(tw);
    }

    ULONGLONG now = GetTickCount64();
    tw->isMinimized = true;
    tw->isActive = false;
    tw->lastTuckedTick = now;

    if (app->lastActiveAppHwnd == minimizedHwnd) {
        app->lastActiveAppHwnd = NULL;
    }

    app->targetScrollY = 0.0f;
    app->scrollY = 0.0f;
    BuildStageGroups(app);
    StageRenderer_UpdateLayout(app);

    app->targetVisible = true;
    app->peekUntilTick = now + 1500;
    if (app->slideProgress < 0.7f) {
        app->slideProgress = 0.7f;
    }

    for (int g = 0; g < app->groupCount; ++g) {
        for (int k = 0; k < app->groups[g].windowCount; ++k) {
            if (app->groups[g].windowIndices[k] == idx) {
                int stripX = (app->config.dockSide == DOCK_LEFT)
                    ? app->workArea.left : (app->workArea.right - app->stripWidth);
                RECT cb = app->groups[g].cardBounds;
                RECT toRect = {
                    stripX + cb.left,
                    app->stripY + cb.top,
                    stripX + cb.right,
                    app->stripY + cb.bottom
                };
                FlyAnim_Start(app, FLY_SLOT_MINIMIZE, tw, app->groups[g].groupKey,
                              fromRect, toRect, false, NULL, 0);
                return;
            }
        }
    }
}

void Stage_AddGroupToCurrentStage(AppState* app, int groupIndex) {
    if (groupIndex < 0 || groupIndex >= app->groupCount) return;
    StageGroup target = app->groups[groupIndex];
    if (target.windowCount <= 0) return;

    int primaryIdx = target.windowIndices[0];
    if (primaryIdx < 0 || primaryIdx >= app->windowCount) return;

    int stripX = (app->config.dockSide == DOCK_LEFT)
        ? app->workArea.left : (app->workArea.right - app->stripWidth);
    RECT cardFromRect = {
        stripX + target.cardBounds.left,
        app->stripY + target.cardBounds.top,
        stripX + target.cardBounds.right,
        app->stripY + target.cardBounds.bottom
    };

    int sharedId = 0;
    for (int i = 0; i < app->windowCount; ++i) {
        if (!app->windows[i].isMinimized && app->windows[i].customStageId > 0) {
            sharedId = app->windows[i].customStageId;
            break;
        }
    }
    if (sharedId == 0) {
        if (app->nextCustomStageId <= 0) app->nextCustomStageId = 1;
        sharedId = app->nextCustomStageId++;
    }

    for (int i = 0; i < app->windowCount; ++i) {
        if (!app->windows[i].isMinimized) {
            app->windows[i].customStageId = sharedId;
        }
    }

    HWND restoreHwnds[MAX_GROUP_WINDOWS];
    int restoreCount = 0;
    for (int i = 0; i < target.windowCount && restoreCount < MAX_GROUP_WINDOWS; ++i) {
        int wIdx = target.windowIndices[i];
        if (wIdx >= 0 && wIdx < app->windowCount && IsWindow(app->windows[wIdx].hwnd)) {
            app->windows[wIdx].customStageId = sharedId;
            app->windows[wIdx].isMinimized = false;
            restoreHwnds[restoreCount++] = app->windows[wIdx].hwnd;
        }
    }
    if (restoreCount <= 0) return;

    RECT restoreToRect = {0};
    ResolveWindowDesktopRect(app, &app->windows[primaryIdx], restoreHwnds[0], &restoreToRect);

    // Fly the added Stage Group smoothly from the left strip onto the current desktop Stage!
    FlyAnim_Start(app, FLY_SLOT_RESTORE, &app->windows[primaryIdx], target.groupKey,
                  cardFromRect, restoreToRect, true, restoreHwnds, restoreCount);

    app->lastActiveAppHwnd = restoreHwnds[0];
    BuildStageGroups(app);
    StageRenderer_UpdateLayout(app);
}

void Stage_SplitGroup(AppState* app, int groupIndex) {
    if (groupIndex < 0 || groupIndex >= app->groupCount) return;
    StageGroup target = app->groups[groupIndex];
    if (target.windowCount <= 1) return;

    // Check if the group contains multiple windows of the same app
    bool hasSameAppPair = false;
    for (int i = 0; i < target.windowCount && !hasSameAppPair; ++i) {
        int a = target.windowIndices[i];
        for (int j = i + 1; j < target.windowCount; ++j) {
            int b = target.windowIndices[j];
            if (a >= 0 && a < app->windowCount && b >= 0 && b < app->windowCount) {
                if (_wcsicmp(app->windows[a].exeKey, app->windows[b].exeKey) == 0) {
                    hasSameAppPair = true;
                    break;
                }
            }
        }
    }

    // Separate every window in this group into its own card!
    // If they are different apps (customStageId > 0), setting customStageId = 0 returns them
    // to clean per-app groups; if same-app windows were stacked together, setting -1 explicitly
    // splits them into independent single-window cards even when groupByApp is enabled!
    ULONGLONG baseTick = GetTickCount64();
    for (int i = 0; i < target.windowCount; ++i) {
        int wIdx = target.windowIndices[i];
        if (wIdx >= 0 && wIdx < app->windowCount) {
            app->windows[wIdx].customStageId = hasSameAppPair ? -1 : 0;
            // Keep split siblings adjacent in MRU order
            if (app->windows[wIdx].lastTuckedTick > 0) {
                app->windows[wIdx].lastTuckedTick = baseTick - (ULONGLONG)i;
            }
        }
    }

    BuildStageGroups(app);
    StageRenderer_UpdateLayout(app);
    app->contentDirty = true;
}

bool Stage_HasMergedActiveStage(const AppState* app) {
    int visibleCount = 0;
    int activeCustomId = 0;
    for (int i = 0; i < app->windowCount; ++i) {
        if (!app->windows[i].isMinimized) {
            visibleCount++;
            if (app->windows[i].isActive && app->windows[i].customStageId > 0) {
                activeCustomId = app->windows[i].customStageId;
            }
        }
    }
    if (activeCustomId > 0) {
        int sameStage = 0;
        for (int i = 0; i < app->windowCount; ++i) {
            if (app->windows[i].customStageId == activeCustomId) sameStage++;
        }
        if (sameStage > 1) return true;
    }
    return visibleCount > 1;
}

void Stage_SplitActiveStage(AppState* app) {
    // Keep the currently foreground window on the Center Stage,
    // and separate all other merged/visible windows into independent cards on the left strip!
    HWND keepHwnd = app->lastActiveAppHwnd;
    if (!keepHwnd || !IsWindow(keepHwnd) || IsIconic(keepHwnd)) {
        for (int i = 0; i < app->windowCount; ++i) {
            if (!app->windows[i].isMinimized) {
                keepHwnd = app->windows[i].hwnd;
                break;
            }
        }
    }
    if (!keepHwnd) return;

    int keepIdx = FindExistingWindow(app, keepHwnd);
    int keepCustomId = (keepIdx >= 0) ? app->windows[keepIdx].customStageId : 0;

    int firstDetachedIdx = -1;
    RECT detachedFromRect = {0};
    ULONGLONG now = GetTickCount64();

    if (keepIdx >= 0) {
        app->windows[keepIdx].customStageId = -1;
        app->windows[keepIdx].isActive = true;
    }

    for (int i = 0; i < app->windowCount; ++i) {
        if (i == keepIdx) continue;
        TrackedWindow* tw = &app->windows[i];
        bool sameCustom = (keepCustomId > 0 && tw->customStageId == keepCustomId);
        bool onStageNow = !tw->isMinimized;

        if (sameCustom || onStageNow) {
            // Explicitly separate into independent cards so even same-app pairs split cleanly
            tw->customStageId = -1;

            if (onStageNow) {
                if (!tw->hasSnapshot) Stage_CaptureWindowSnapshot(tw);
                RECT vr = {0};
                if (QueryVisibleWindowBounds(tw->hwnd, &vr)) {
                    tw->lastScreenRect = vr;
                    tw->hasScreenRect = true;
                }
                if (firstDetachedIdx < 0) {
                    firstDetachedIdx = i;
                    detachedFromRect = tw->lastScreenRect;
                }
                tw->isMinimized = true;
                tw->isActive = false;
                tw->lastTuckedTick = now - (ULONGLONG)i;
                ShowWindowAsync(tw->hwnd, SW_MINIMIZE);
            }
        }
    }

    BuildStageGroups(app);
    StageRenderer_UpdateLayout(app);
    app->contentDirty = true;

    // Fly the separated companion window smoothly into the left Stage Manager strip!
    if (firstDetachedIdx >= 0 && detachedFromRect.right > detachedFromRect.left + 40) {
        app->targetVisible = true;
        app->peekUntilTick = now + 1400;
        for (int g = 0; g < app->groupCount; ++g) {
            for (int k = 0; k < app->groups[g].windowCount; ++k) {
                if (app->groups[g].windowIndices[k] == firstDetachedIdx) {
                    int stripX = (app->config.dockSide == DOCK_LEFT)
                        ? app->workArea.left : (app->workArea.right - app->stripWidth);
                    RECT cb = app->groups[g].cardBounds;
                    RECT toRect = {
                        stripX + cb.left,
                        app->stripY + cb.top,
                        stripX + cb.right,
                        app->stripY + cb.bottom
                    };
                    FlyAnim_Start(app, FLY_SLOT_MINIMIZE, &app->windows[firstDetachedIdx],
                                  app->groups[g].groupKey, detachedFromRect, toRect,
                                  false, NULL, 0);
                    return;
                }
            }
        }
    }
}

void Stage_CloseGroup(AppState* app, int groupIndex) {
    if (groupIndex < 0 || groupIndex >= app->groupCount) return;
    StageGroup* sg = &app->groups[groupIndex];
    for (int i = 0; i < sg->windowCount; ++i) {
        int wIdx = sg->windowIndices[i];
        if (wIdx >= 0 && wIdx < app->windowCount) {
            HWND h = app->windows[wIdx].hwnd;
            if (IsWindow(h)) PostMessageW(h, WM_CLOSE, 0, 0);
        }
    }
}

void Stage_RestoreAllWindows(AppState* app) {
    for (int i = 0; i < app->windowCount; ++i) {
        app->windows[i].customStageId = 0;
        HWND h = app->windows[i].hwnd;
        if (IsWindow(h) && IsIconic(h)) {
            ShowWindowAsync(h, SW_RESTORE);
        }
    }
}

void Stage_ShowDesktop(void) {
    INPUT inputs[4];
    memset(inputs, 0, sizeof(inputs));
    inputs[0].type = INPUT_KEYBOARD; inputs[0].ki.wVk = VK_LWIN;
    inputs[1].type = INPUT_KEYBOARD; inputs[1].ki.wVk = 'D';
    inputs[2].type = INPUT_KEYBOARD; inputs[2].ki.wVk = 'D'; inputs[2].ki.dwFlags = KEYEVENTF_KEYUP;
    inputs[3].type = INPUT_KEYBOARD; inputs[3].ki.wVk = VK_LWIN; inputs[3].ki.dwFlags = KEYEVENTF_KEYUP;
    SendInput(4, inputs, sizeof(INPUT));
}

bool Stage_DoesActiveWindowOverlapStrip(const AppState* app) {
    HWND fg = GetForegroundWindow();
    if (!fg || fg == app->hwnd) return false;
    if (!IsStageCandidate(fg, app->hwnd)) return false;
    if (IsIconic(fg)) return false;
    if (IsZoomed(fg)) return true;

    RECT r = {0};
    if (FAILED(DwmGetWindowAttribute(fg, DWMWA_EXTENDED_FRAME_BOUNDS, &r, sizeof(r)))) {
        if (!GetWindowRect(fg, &r)) return false;
    }

    int stripReach = DipToPx(app, app->config.cardWidthDip + 16);
    if (app->config.dockSide == DOCK_LEFT) {
        return (r.left < app->workArea.left + stripReach);
    } else {
        return (r.right > app->workArea.right - stripReach);
    }
}
