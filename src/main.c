#include "app.h"
#include <mmsystem.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static AppState g_app;
static const wchar_t* WND_CLASS_NAME = L"MacStageBarClass";
static const wchar_t* SINGLE_INSTANCE_MUTEX = L"Local\\MacStageBar_SingleInstance_Mutex";

typedef BOOL (WINAPI *PFN_SetProcessDpiAwarenessContext)(HANDLE);
typedef UINT (WINAPI *PFN_GetDpiForWindow)(HWND);

static void EnablePerMonitorDpiAwareness(void) {
    HMODULE hUser32 = GetModuleHandleW(L"user32.dll");
    if (hUser32) {
        PFN_SetProcessDpiAwarenessContext fn =
            (PFN_SetProcessDpiAwarenessContext)(void*)GetProcAddress(hUser32, "SetProcessDpiAwarenessContext");
        if (fn && fn((HANDLE)(intptr_t)-4)) return;
    }
    SetProcessDPIAware();
}

static UINT QueryWindowDpi(HWND hwnd) {
    HMODULE hUser32 = GetModuleHandleW(L"user32.dll");
    if (hUser32) {
        PFN_GetDpiForWindow fn = (PFN_GetDpiForWindow)(void*)GetProcAddress(hUser32, "GetDpiForWindow");
        if (fn && hwnd) {
            UINT d = fn(hwnd);
            if (d > 0) return d;
        }
    }
    HDC hdc = GetDC(NULL);
    UINT dpi = (UINT)GetDeviceCaps(hdc, LOGPIXELSX);
    ReleaseDC(NULL, hdc);
    return dpi > 0 ? dpi : 96;
}

static HICON CreateStageManagerIcon(void) {
    const int W = 32, H = 32;
    BITMAPV5HEADER bi;
    memset(&bi, 0, sizeof(bi));
    bi.bV5Size = sizeof(bi);
    bi.bV5Width = W;
    bi.bV5Height = -H;
    bi.bV5Planes = 1;
    bi.bV5BitCount = 32;
    bi.bV5Compression = BI_BITFIELDS;
    bi.bV5RedMask   = 0x00FF0000;
    bi.bV5GreenMask = 0x0000FF00;
    bi.bV5BlueMask  = 0x000000FF;
    bi.bV5AlphaMask = 0xFF000000;

    DWORD* bits = NULL;
    HDC hdc = GetDC(NULL);
    HBITMAP hColor = CreateDIBSection(hdc, (BITMAPINFO*)&bi, DIB_RGB_COLORS, (void**)&bits, NULL, 0);
    HBITMAP hMask = CreateBitmap(W, H, 1, 1, NULL);
    ReleaseDC(NULL, hdc);

    if (bits) {
        for (int y = 0; y < H; ++y) {
            for (int x = 0; x < W; ++x) {
                float cx = x - 15.5f, cy = y - 15.5f;
                float ax = fabsf(cx) - 9.5f, ay = fabsf(cy) - 9.5f;
                float dx = ax > 0 ? ax : 0, dy = ay > 0 ? ay : 0;
                float dist = sqrtf(dx * dx + dy * dy) - 5.2f;
                if (dist > 0.6f) { bits[y * W + x] = 0; continue; }

                float alpha = dist < -0.5f ? 1.0f : (0.6f - dist) / 1.1f;
                if (alpha < 0.0f) alpha = 0.0f;
                if (alpha > 1.0f) alpha = 1.0f;

                float t = (float)y / (float)(H - 1);
                BYTE r = (BYTE)(24 + t * 62);
                BYTE g = (BYTE)(142 - t * 48);
                BYTE b = (BYTE)(255 - t * 14);

                bool isLeftCard = (x >= 5 && x <= 10) &&
                                  ((y >= 7 && y <= 11) || (y >= 14 && y <= 18) || (y >= 21 && y <= 25));
                bool isMainStage = (x >= 14 && x <= 26 && y >= 8 && y <= 24);
                if (isLeftCard || isMainStage) { r = 250; g = 252; b = 255; }

                BYTE a = (BYTE)(alpha * 255.0f + 0.5f);
                bits[y * W + x] = ((DWORD)a << 24) | ((DWORD)r << 16) | ((DWORD)g << 8) | (DWORD)b;
            }
        }
    }

    ICONINFO ii;
    memset(&ii, 0, sizeof(ii));
    ii.fIcon = TRUE;
    ii.hbmColor = hColor;
    ii.hbmMask = hMask;
    HICON hIcon = CreateIconIndirect(&ii);
    if (hColor) DeleteObject(hColor);
    if (hMask) DeleteObject(hMask);
    return hIcon;
}

static void EnsureAnimationTimer(AppState* app) {
    if (!app->animTimerRunning && app->hwnd) {
        timeBeginPeriod(1);
        QueryPerformanceCounter(&app->lastAnimQpc);
        SetTimer(app->hwnd, TIMER_ANIMATION, 12, NULL);
        app->animTimerRunning = true;
    }
}

static void StopAnimationTimer(AppState* app) {
    if (app->animTimerRunning) {
        if (app->hwnd) KillTimer(app->hwnd, TIMER_ANIMATION);
        timeEndPeriod(1);
        app->animTimerRunning = false;
    }
}

static void UpdateMonitorMetrics(AppState* app) {
    POINT pt = { 0, 0 };
    HMONITOR hMon = MonitorFromPoint(pt, MONITOR_DEFAULTTOPRIMARY);
    MONITORINFO mi;
    memset(&mi, 0, sizeof(mi));
    mi.cbSize = sizeof(mi);
    if (GetMonitorInfoW(hMon, &mi)) {
        app->workArea = mi.rcWork;
    } else {
        SystemParametersInfoW(SPI_GETWORKAREA, 0, &app->workArea, 0);
    }

    app->dpi = QueryWindowDpi(app->hwnd);
    app->scale = (float)app->dpi / 96.0f;

    int cwDip = app->config.cardWidthDip;
    if (cwDip < CARD_WIDTH_MIN_DIP) cwDip = CARD_WIDTH_MIN_DIP;
    if (cwDip > CARD_WIDTH_MAX_DIP) cwDip = CARD_WIDTH_MAX_DIP;

    // Wide enough for resizable card + hover scale/nudge + 3D shadow + stacked fan + drag handle
    app->stripWidth = DipToPx(app, cwDip + 88);
    app->stripHeight = app->workArea.bottom - app->workArea.top;
    app->stripY = app->workArea.top;
}

static void ApplyCardWidthDip(AppState* app, int newWidthDip, bool saveNow) {
    if (newWidthDip < CARD_WIDTH_MIN_DIP) newWidthDip = CARD_WIDTH_MIN_DIP;
    if (newWidthDip > CARD_WIDTH_MAX_DIP) newWidthDip = CARD_WIDTH_MAX_DIP;
    if (newWidthDip == app->config.cardWidthDip && !saveNow) return;

    app->config.cardWidthDip = newWidthDip;
    if (saveNow) Config_Save(&app->config);
    app->resizeHudUntilTick = GetTickCount64() + 1100;
    UpdateMonitorMetrics(app);
    StageRenderer_UpdateLayout(app);
    StageRenderer_Present(app);
    EnsureAnimationTimer(app);
}

static void ScheduleRefresh(AppState* app) {
    if (!app->hwnd) return;
    if (!app->refreshPending) {
        app->refreshPending = true;
        SetTimer(app->hwnd, TIMER_REFRESH_DEBOUNCE, 85, NULL);
    }
}

static void UpdateSmartVisibility(AppState* app) {
    if (app->paused) {
        app->targetVisible = false;
        return;
    }
    if (app->config.hideMode == HIDE_NEVER) {
        app->overlapHidden = false;
        app->targetVisible = true;
    } else if (app->config.hideMode == HIDE_ALWAYS) {
        app->overlapHidden = true;
        if (!app->pointerInside) app->targetVisible = false;
    } else {
        // HIDE_SMART (authentic macOS Stage Manager behavior!)
        bool overlaps = Stage_DoesActiveWindowOverlapStrip(app);
        app->overlapHidden = overlaps;
        if (!overlaps) {
            app->targetVisible = true;
            app->mouseLeaveTick = 0;
        } else if (!app->pointerInside) {
            // Will glide out smoothly when cursor leaves strip area
            if (app->mouseLeaveTick == 0) {
                app->mouseLeaveTick = GetTickCount64();
            }
        }
    }
}

static void PerformRefresh(AppState* app) {
    app->refreshPending = false;
    KillTimer(app->hwnd, TIMER_REFRESH_DEBOUNCE);
    Stage_Refresh(app);
    UpdateSmartVisibility(app);
    StageRenderer_UpdateLayout(app);
    StageRenderer_Present(app);
    EnsureAnimationTimer(app);
}

static void ShowContextMenu(AppState* app, int screenX, int screenY, int cardGroupIdx) {
    HMENU hMenu = CreatePopupMenu();
    if (!hMenu) return;

    app->contextMenuGroupIdx = cardGroupIdx;

    // Context-aware Split actions right at the top when applicable!
    bool addedSplitSection = false;
    if (cardGroupIdx >= 0 && cardGroupIdx < app->groupCount &&
        app->groups[cardGroupIdx].windowCount > 1) {
        wchar_t splitTxt[128];
        swprintf(splitTxt, 128, L"\u62c6\u5206\u6b64\u5408\u5e76\u9875\u9762\u7ec4\uff08\u5c06 %d \u4e2a\u7a97\u53e3\u5206\u5f00\uff09\tAlt+\u70b9\u51fb",
                 app->groups[cardGroupIdx].windowCount);
        AppendMenuW(hMenu, MF_STRING, IDM_SPLIT_GROUP, splitTxt);
        addedSplitSection = true;
    }
    if (Stage_HasMergedActiveStage(app)) {
        AppendMenuW(hMenu, MF_STRING, IDM_SPLIT_ACTIVE_STAGE,
                    L"\u62c6\u5206\u5f53\u524d\u821e\u53f0\u7684\u5408\u5e76\u9875\u9762");
        addedSplitSection = true;
    }
    if (addedSplitSection) {
        AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);
    }

    AppendMenuW(hMenu, MF_STRING | (!app->paused ? MF_CHECKED : 0), IDM_TOGGLE_ENABLED,
                L"\u542f\u7528\u53f0\u524d\u8c03\u5ea6 (Stage Manager)\tAlt+Shift+S");
    AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);

    AppendMenuW(hMenu, MF_STRING | (app->config.hideMode == HIDE_SMART ? MF_CHECKED : 0),
                IDM_HIDE_SMART, L"\u667a\u80fd\u907f\u8ba9\uff08\u7a97\u53e3\u906e\u6321\u65f6\u81ea\u52a8\u9690\u85cf\uff0c\u4eff macOS\uff09");
    AppendMenuW(hMenu, MF_STRING | (app->config.hideMode == HIDE_NEVER ? MF_CHECKED : 0),
                IDM_HIDE_NEVER, L"\u59cb\u7ec8\u60ac\u6d6e\u663e\u793a");
    AppendMenuW(hMenu, MF_STRING | (app->config.hideMode == HIDE_ALWAYS ? MF_CHECKED : 0),
                IDM_HIDE_ALWAYS, L"\u59cb\u7ec8\u8fb9\u7f18\u81ea\u52a8\u9690\u85cf");
    AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);

    AppendMenuW(hMenu, MF_STRING | (app->config.stageFocusMode ? MF_CHECKED : 0),
                IDM_TOGGLE_SINGLE_FOCUS, L"\u5355\u821e\u53f0\u805a\u7126\uff08\u5207\u6362\u65f6\u6536\u8d77\u5176\u4ed6\u5e94\u7528\uff09");
    AppendMenuW(hMenu, MF_STRING | (app->config.hideActiveInStrip ? MF_CHECKED : 0),
                IDM_TOGGLE_HIDE_ACTIVE, L"\u4fa7\u8fb9\u9690\u85cf\u5f53\u524d\u821e\u53f0\u5e94\u7528\uff08\u4eff macOS\uff09");
    AppendMenuW(hMenu, MF_STRING | (app->config.groupByApp ? MF_CHECKED : 0),
                IDM_TOGGLE_GROUP_BY_APP, L"\u6309\u5e94\u7528\u53e0\u653e\u5206\u7ec4");
    AppendMenuW(hMenu, MF_STRING | (app->config.enable3DTilt ? MF_CHECKED : 0),
                IDM_TOGGLE_3D_TILT, L"3D \u900f\u89c6\u503e\u659c\u6548\u679c");
    AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);

    AppendMenuW(hMenu, MF_STRING | (app->config.dockSide == DOCK_LEFT ? MF_CHECKED : 0),
                IDM_DOCK_LEFT, L"\u505c\u9760\u5728\u5c4f\u5e55\u5de6\u4fa7");
    AppendMenuW(hMenu, MF_STRING | (app->config.dockSide == DOCK_RIGHT ? MF_CHECKED : 0),
                IDM_DOCK_RIGHT, L"\u505c\u9760\u5728\u5c4f\u5e55\u53f3\u4fa7");
    AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);

    AppendMenuW(hMenu, MF_STRING | (app->config.theme == THEME_DARK ? MF_CHECKED : 0),
                IDM_THEME_DARK, L"\u6df1\u8272\u6bdb\u73bb\u7483\u98ce\u683c");
    AppendMenuW(hMenu, MF_STRING | (app->config.theme == THEME_LIGHT ? MF_CHECKED : 0),
                IDM_THEME_LIGHT, L"\u6d45\u8272\u6bdb\u73bb\u7483\u98ce\u683c");
    AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);

    // Stage Manager size submenu (also supports dragging inner handle or Ctrl+Wheel!)
    HMENU hSizeMenu = CreatePopupMenu();
    if (hSizeMenu) {
        int cw = app->config.cardWidthDip;
        AppendMenuW(hSizeMenu, MF_STRING | (cw <= 144 ? MF_CHECKED : 0),
                    IDM_SIZE_SMALL, L"\u5c0f\u53f7\uff08\u7d27\u51d1 132px\uff09");
        AppendMenuW(hSizeMenu, MF_STRING | (cw > 144 && cw <= 184 ? MF_CHECKED : 0),
                    IDM_SIZE_MEDIUM, L"\u6807\u51c6\uff08\u9ed8\u8ba4 166px\uff09");
        AppendMenuW(hSizeMenu, MF_STRING | (cw > 184 && cw <= 225 ? MF_CHECKED : 0),
                    IDM_SIZE_LARGE, L"\u5927\u53f7\uff08\u8212\u9002 204px\uff09");
        AppendMenuW(hSizeMenu, MF_STRING | (cw > 225 ? MF_CHECKED : 0),
                    IDM_SIZE_XLARGE, L"\u7279\u5927\uff08\u6e05\u6670 246px\uff09");
        AppendMenuW(hSizeMenu, MF_SEPARATOR, 0, NULL);
        AppendMenuW(hSizeMenu, MF_STRING, IDM_SIZE_INC, L"\u653e\u5927 (+16px)\tCtrl+\u4e0a\u6eda");
        AppendMenuW(hSizeMenu, MF_STRING, IDM_SIZE_DEC, L"\u7f29\u5c0f (-16px)\tCtrl+\u4e0b\u6eda");
        AppendMenuW(hMenu, MF_POPUP, (UINT_PTR)hSizeMenu, L"\u8c03\u5ea6\u680f\u5927\u5c0f\uff08\u53ef\u62d6\u52a8\u8fb9\u7f18\u624b\u67c4\uff09");
    }
    AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);

    AppendMenuW(hMenu, MF_STRING, IDM_RESTORE_ALL, L"\u6062\u590d\u6240\u6709\u5df2\u6536\u8d77\u7a97\u53e3");
    AppendMenuW(hMenu, MF_STRING, IDM_SHOW_DESKTOP, L"\u663e\u793a\u684c\u9762");
    AppendMenuW(hMenu, MF_STRING | (Config_IsAutoStartEnabled() ? MF_CHECKED : 0),
                IDM_AUTOSTART, L"\u5f00\u673a\u81ea\u52a8\u542f\u52a8");
    AppendMenuW(hMenu, MF_SEPARATOR, 0, NULL);
    AppendMenuW(hMenu, MF_STRING, IDM_EXIT, L"\u9000\u51fa MacStageBar");

    SetForegroundWindow(app->hwnd);
    TrackPopupMenu(hMenu, TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON,
                   screenX, screenY, 0, app->hwnd, NULL);
    PostMessageW(app->hwnd, WM_NULL, 0, 0);
    DestroyMenu(hMenu);
}

static void HandleCommand(AppState* app, UINT cmdId) {
    switch (cmdId) {
        case IDM_TOGGLE_ENABLED:
            app->paused = !app->paused;
            if (!app->paused) {
                PerformRefresh(app);
            } else {
                app->targetVisible = false;
                EnsureAnimationTimer(app);
            }
            break;

        case IDM_HIDE_SMART:
            app->config.hideMode = HIDE_SMART;
            Config_Save(&app->config);
            UpdateSmartVisibility(app);
            EnsureAnimationTimer(app);
            break;

        case IDM_HIDE_NEVER:
            app->config.hideMode = HIDE_NEVER;
            Config_Save(&app->config);
            UpdateSmartVisibility(app);
            EnsureAnimationTimer(app);
            break;

        case IDM_HIDE_ALWAYS:
            app->config.hideMode = HIDE_ALWAYS;
            Config_Save(&app->config);
            UpdateSmartVisibility(app);
            EnsureAnimationTimer(app);
            break;

        case IDM_TOGGLE_SINGLE_FOCUS:
            app->config.stageFocusMode = !app->config.stageFocusMode;
            Config_Save(&app->config);
            break;

        case IDM_TOGGLE_HIDE_ACTIVE:
            app->config.hideActiveInStrip = !app->config.hideActiveInStrip;
            Config_Save(&app->config);
            PerformRefresh(app);
            break;

        case IDM_TOGGLE_GROUP_BY_APP:
            app->config.groupByApp = !app->config.groupByApp;
            Config_Save(&app->config);
            PerformRefresh(app);
            break;

        case IDM_TOGGLE_3D_TILT:
            app->config.enable3DTilt = !app->config.enable3DTilt;
            Config_Save(&app->config);
            StageRenderer_Present(app);
            break;

        case IDM_DOCK_LEFT:
            app->config.dockSide = DOCK_LEFT;
            Config_Save(&app->config);
            UpdateSmartVisibility(app);
            StageRenderer_UpdateLayout(app);
            StageRenderer_Present(app);
            EnsureAnimationTimer(app);
            break;

        case IDM_DOCK_RIGHT:
            app->config.dockSide = DOCK_RIGHT;
            Config_Save(&app->config);
            UpdateSmartVisibility(app);
            StageRenderer_UpdateLayout(app);
            StageRenderer_Present(app);
            EnsureAnimationTimer(app);
            break;

        case IDM_THEME_DARK:
            app->config.theme = THEME_DARK;
            Config_Save(&app->config);
            StageRenderer_Present(app);
            break;

        case IDM_THEME_LIGHT:
            app->config.theme = THEME_LIGHT;
            Config_Save(&app->config);
            StageRenderer_Present(app);
            break;

        case IDM_RESTORE_ALL:
            Stage_RestoreAllWindows(app);
            ScheduleRefresh(app);
            break;

        case IDM_SHOW_DESKTOP:
            Stage_ShowDesktop();
            ScheduleRefresh(app);
            break;

        case IDM_AUTOSTART:
            Config_SetAutoStart(!Config_IsAutoStartEnabled());
            break;

        case IDM_SIZE_SMALL:
            ApplyCardWidthDip(app, 132, true);
            break;

        case IDM_SIZE_MEDIUM:
            ApplyCardWidthDip(app, CARD_WIDTH_DEF_DIP, true);
            break;

        case IDM_SIZE_LARGE:
            ApplyCardWidthDip(app, 204, true);
            break;

        case IDM_SIZE_XLARGE:
            ApplyCardWidthDip(app, 246, true);
            break;

        case IDM_SIZE_INC:
            ApplyCardWidthDip(app, app->config.cardWidthDip + 16, true);
            break;

        case IDM_SIZE_DEC:
            ApplyCardWidthDip(app, app->config.cardWidthDip - 16, true);
            break;

        case IDM_SPLIT_GROUP:
            if (app->contextMenuGroupIdx >= 0 && app->contextMenuGroupIdx < app->groupCount) {
                Stage_SplitGroup(app, app->contextMenuGroupIdx);
                EnsureAnimationTimer(app);
            }
            app->contextMenuGroupIdx = -1;
            break;

        case IDM_SPLIT_ACTIVE_STAGE:
            Stage_SplitActiveStage(app);
            EnsureAnimationTimer(app);
            break;

        case IDM_EXIT:
            DestroyWindow(app->hwnd);
            break;
    }
}

static void StepAnimations(AppState* app) {
    // True frame-rate-independent delta time via QueryPerformanceCounter
    LARGE_INTEGER nowQpc;
    QueryPerformanceCounter(&nowQpc);
    float dt = 0.016f;
    if (app->qpcFreq.QuadPart > 0 && app->lastAnimQpc.QuadPart > 0) {
        dt = (float)(nowQpc.QuadPart - app->lastAnimQpc.QuadPart) / (float)app->qpcFreq.QuadPart;
        if (dt < 0.002f) dt = 0.002f;
        if (dt > 0.050f) dt = 0.050f;
    }
    app->lastAnimQpc = nowQpc;

    float kSlide  = 1.0f - expf(-16.0f * dt);
    float kScroll = 1.0f - expf(-18.0f * dt);
    float kHover  = 1.0f - expf(-18.0f * dt);
    float kReflow = 1.0f - expf(-16.0f * dt);
    float kHandle = 1.0f - expf(-15.0f * dt);

    bool stillAnim = false;
    bool slideChanged = false;
    bool contentChanged = app->contentDirty;

    // 1. Glide in / out (GPU-only UpdateLayeredWindow move when nothing else changed!)
    float desiredSlide = (!app->paused && app->targetVisible && app->groupCount > 0) ? 1.0f : 0.0f;
    float sDiff = desiredSlide - app->slideProgress;
    if (fabsf(sDiff) > 0.003f) {
        app->slideProgress += sDiff * kSlide;
        slideChanged = true;
        stillAnim = true;
    } else if (app->slideProgress != desiredSlide) {
        app->slideProgress = desiredSlide;
        slideChanged = true;
        stillAnim = true;
    }

    // 2. Smooth scroll
    float scDiff = app->targetScrollY - app->scrollY;
    if (fabsf(scDiff) > 0.35f) {
        app->scrollY += scDiff * kScroll;
        contentChanged = true;
        stillAnim = true;
    } else if (app->scrollY != app->targetScrollY) {
        app->scrollY = app->targetScrollY;
        contentChanged = true;
        stillAnim = true;
    }

    // 3. Per-group hover scale + smooth vertical slot reflow
    int baseCardW = DipToPx(app, app->config.cardWidthDip);
    int baseCardH = (int)(baseCardW * 0.65f + 0.5f);
    int slotGap = (int)(baseCardH * 0.24f + 0.5f);
    int minGap = DipToPx(app, 18), maxGap = DipToPx(app, 34);
    if (slotGap < minGap) slotGap = minGap;
    if (slotGap > maxGap) slotGap = maxGap;
    int slotStep = baseCardH + slotGap;
    int totalH = (app->groupCount > 0) ? (app->groupCount * baseCardH + (app->groupCount - 1) * slotGap) : 0;
    int padY = DipToPx(app, 36);
    int availH = app->stripHeight - padY * 2;
    float startY = (totalH < availH)
        ? ((float)(app->stripHeight - totalH) * 0.5f)
        : ((float)padY - app->scrollY);

    for (int i = 0; i < app->groupCount; ++i) {
        StageGroup* sg = &app->groups[i];
        bool isHov = (!app->isResizing && app->hoverHit.groupIndex == i && app->hoverHit.zone != HIT_NONE);
        float targetHov = isHov ? 1.0f : 0.0f;
        float hDiff = targetHov - sg->hoverAnim;
        if (fabsf(hDiff) > 0.008f) {
            sg->hoverAnim += hDiff * kHover;
            contentChanged = true;
            stillAnim = true;
        } else if (sg->hoverAnim != targetHov) {
            sg->hoverAnim = targetHov;
            contentChanged = true;
            stillAnim = true;
        }

        float targetY = startY + i * (float)slotStep;
        if (!sg->curYInit) {
            sg->curY = targetY;
            sg->curYInit = true;
            contentChanged = true;
        } else {
            float yDiff = targetY - sg->curY;
            if (fabsf(yDiff) > 0.35f) {
                sg->curY += yDiff * kReflow;
                contentChanged = true;
                stillAnim = true;
            } else if (sg->curY != targetY) {
                sg->curY = targetY;
                contentChanged = true;
                stillAnim = true;
            }
        }
    }

    // 4. Resize handle fade in/out smoothly
    bool showHandle = app->pointerInside || app->isResizing ||
                      (GetTickCount64() < app->resizeHudUntilTick);
    float targetHandleAlpha = showHandle ? 1.0f : 0.0f;
    float rDiff = targetHandleAlpha - app->resizeHandleAlpha;
    if (fabsf(rDiff) > 0.01f) {
        app->resizeHandleAlpha += rDiff * kHandle;
        contentChanged = true;
        stillAnim = true;
    } else if (app->resizeHandleAlpha != targetHandleAlpha) {
        app->resizeHandleAlpha = targetHandleAlpha;
        contentChanged = true;
        stillAnim = true;
    }
    if (GetTickCount64() < app->resizeHudUntilTick) {
        stillAnim = true;
    }

    // 5. Step dual concurrent flying animations (minimize-in & restore-out)
    if (FlyAnim_IsAnyActive(app)) {
        if (FlyAnim_StepAll(app)) {
            stillAnim = true;
        } else {
            ScheduleRefresh(app);
            contentChanged = true;
            stillAnim = true;
        }
    }

    if (contentChanged) {
        StageRenderer_UpdateLayout(app);
    }

    // Keep hover state in sync with physical cursor while sliding/reflowing
    if (!app->isResizing && app->slideProgress > 0.35f) {
        POINT cpt;
        if (GetCursorPos(&cpt) && ScreenToClient(app->hwnd, &cpt)) {
            if (cpt.x >= 0 && cpt.x < app->stripWidth && cpt.y >= 0 && cpt.y < app->stripHeight) {
                HitResult hit = StageRenderer_HitTest(app, cpt.x, cpt.y);
                if (hit.zone != app->hoverHit.zone || hit.groupIndex != app->hoverHit.groupIndex) {
                    app->hoverHit = hit;
                    contentChanged = true;
                    stillAnim = true;
                }
            }
        }
    }

    if (contentChanged) {
        StageRenderer_Present(app);
    } else if (slideChanged) {
        // Pure GPU compositor move/fade (0.03ms, ZERO CPU pixel repaint!)
        StageRenderer_MoveSlideOnly(app);
    }

    if (!stillAnim && app->animTimerRunning) {
        StopAnimationTimer(app);
        // Final crisp bicubic settle paint when animation ends
        if (app->groupCount > 0 && app->slideProgress >= 0.99f) {
            StageRenderer_Present(app);
        }
    }
}

static void PollScreenEdgeAndOverlap(AppState* app) {
    if (app->paused || app->isResizing) return;

    ULONGLONG now = GetTickCount64();

    // Keep strip visible while any flying animation is running / peeking!
    if (FlyAnim_IsAnyActive(app) || now < app->peekUntilTick) {
        if (!app->targetVisible) {
            app->targetVisible = true;
            EnsureAnimationTimer(app);
        }
        return;
    }

    if (app->config.hideMode == HIDE_SMART) {
        bool overlaps = Stage_DoesActiveWindowOverlapStrip(app);
        if (overlaps != app->overlapHidden) {
            app->overlapHidden = overlaps;
            if (!overlaps) {
                app->targetVisible = true;
                app->mouseLeaveTick = 0;
                EnsureAnimationTimer(app);
            }
        }
    }

    bool shouldAutoHide = (app->config.hideMode == HIDE_ALWAYS) ||
                          (app->config.hideMode == HIDE_SMART && app->overlapHidden);
    if (!shouldAutoHide) {
        if (!app->targetVisible) {
            app->targetVisible = true;
            EnsureAnimationTimer(app);
        }
        return;
    }

    POINT pt;
    if (!GetCursorPos(&pt)) return;

    int triggerPx = DipToPx(app, 6);
    bool inY = (pt.y >= app->workArea.top && pt.y <= app->workArea.bottom);
    bool atEdge = (app->config.dockSide == DOCK_LEFT)
        ? (inY && pt.x <= app->workArea.left + triggerPx)
        : (inY && pt.x >= app->workArea.right - triggerPx);

    int reach = DipToPx(app, app->config.cardWidthDip + 62);
    bool insideStripZone = (app->config.dockSide == DOCK_LEFT)
        ? (inY && pt.x >= app->workArea.left && pt.x <= app->workArea.left + reach)
        : (inY && pt.x <= app->workArea.right && pt.x >= app->workArea.right - reach);

    if (atEdge) {
        app->mouseLeaveTick = 0;
        if (!app->targetVisible) {
            app->targetVisible = true;
            Stage_Refresh(app);
            EnsureAnimationTimer(app);
        }
    } else if (app->targetVisible && !insideStripZone) {
        if (app->mouseLeaveTick == 0) {
            app->mouseLeaveTick = now;
        } else if (now - app->mouseLeaveTick > 380) {
            app->targetVisible = false;
            app->mouseLeaveTick = 0;
            EnsureAnimationTimer(app);
        }
    } else if (insideStripZone) {
        app->mouseLeaveTick = 0;
    }
}

static void CALLBACK WinEventProc(HWINEVENTHOOK hHook, DWORD event, HWND hwnd,
                                  LONG idObject, LONG idChild, DWORD dwEventThread, DWORD dwmsEventTime) {
    (void)hHook; (void)dwEventThread; (void)dwmsEventTime;
    if (!g_app.hwnd || g_app.paused) return;
    if (idObject != OBJID_WINDOW || idChild != CHILDID_SELF) return;
    if (!hwnd || hwnd == g_app.hwnd || FlyAnim_IsOverlayHwnd(&g_app, hwnd)) return;

    if (event == EVENT_SYSTEM_MINIMIZESTART) {
        // INSTANT minimize-to-stage shrink & fly animation (zero debounce lag!)
        Stage_OnWindowMinimized(&g_app, hwnd);
        EnsureAnimationTimer(&g_app);
        ScheduleRefresh(&g_app);
        return;
    }

    if (event == EVENT_OBJECT_LOCATIONCHANGE) {
        Stage_UpdateWindowScreenRect(&g_app, hwnd);
        // Only react to active window drag/resize for instant smart overlap hiding
        if (hwnd == g_app.lastActiveAppHwnd && g_app.config.hideMode == HIDE_SMART &&
            !FlyAnim_IsAnyActive(&g_app) && GetTickCount64() >= g_app.peekUntilTick) {
            bool overlaps = Stage_DoesActiveWindowOverlapStrip(&g_app);
            if (overlaps != g_app.overlapHidden) {
                g_app.overlapHidden = overlaps;
                if (!overlaps) {
                    g_app.targetVisible = true;
                    g_app.mouseLeaveTick = 0;
                    EnsureAnimationTimer(&g_app);
                } else if (!g_app.pointerInside && !g_app.isResizing) {
                    g_app.targetVisible = false;
                    EnsureAnimationTimer(&g_app);
                }
            }
        }
        return;
    }

    if (event == EVENT_OBJECT_NAMECHANGE) {
        // Fast O(1) single-window title update without triggering heavy EnumWindows storms!
        Stage_UpdateSingleWindowTitle(&g_app, hwnd);
        if (g_app.hoverHit.zone != HIT_NONE) {
            g_app.contentDirty = true;
            EnsureAnimationTimer(&g_app);
        }
        return;
    }

    if (event == EVENT_SYSTEM_FOREGROUND ||
        event == EVENT_OBJECT_CREATE ||
        event == EVENT_OBJECT_DESTROY ||
        event == EVENT_OBJECT_SHOW ||
        event == EVENT_OBJECT_HIDE ||
        event == EVENT_SYSTEM_MINIMIZEEND) {
        ScheduleRefresh(&g_app);
    }
}

static LRESULT CALLBACK WndProc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    AppState* app = &g_app;

    switch (msg) {
        case WM_CREATE:
            app->hwnd = hwnd;
            QueryPerformanceFrequency(&app->qpcFreq);
            UpdateMonitorMetrics(app);
            FlyAnim_Init(app);
            Stage_WorkerInit(app);

            RegisterHotKey(hwnd, HOTKEY_TOGGLE_STAGE, MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, 'S');

            app->hookForeground = SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND,
                                                  NULL, WinEventProc, 0, 0, WINEVENT_OUTOFCONTEXT);
            app->hookMinimize = SetWinEventHook(EVENT_SYSTEM_MINIMIZESTART, EVENT_SYSTEM_MINIMIZEEND,
                                                NULL, WinEventProc, 0, 0, WINEVENT_OUTOFCONTEXT);
            app->hookObject = SetWinEventHook(EVENT_OBJECT_CREATE, EVENT_OBJECT_NAMECHANGE,
                                              NULL, WinEventProc, 0, 0, WINEVENT_OUTOFCONTEXT);
            app->hookLocation = SetWinEventHook(EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_LOCATIONCHANGE,
                                                NULL, WinEventProc, 0, 0, WINEVENT_OUTOFCONTEXT);

            SetTimer(hwnd, TIMER_EDGE_POLL, 50, NULL);
            SetTimer(hwnd, TIMER_LIVE_CAPTURE, 1400, NULL);

            memset(&app->nid, 0, sizeof(app->nid));
            app->nid.cbSize = sizeof(NOTIFYICONDATAW);
            app->nid.hWnd = hwnd;
            app->nid.uID = 1;
            app->nid.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP;
            app->nid.uCallbackMessage = WM_MSB_TRAYICON;
            app->nid.hIcon = CreateStageManagerIcon();
            wcsncpy(app->nid.szTip, L"MacStageBar - \u4eff macOS \u53f0\u524d\u8c03\u5ea6 (Alt+Shift+S)", 127);
            app->trayAdded = Shell_NotifyIconW(NIM_ADD, &app->nid) ? true : false;

            ShowWindow(hwnd, SW_SHOWNOACTIVATE);
            app->slideProgress = 0.0f;
            PerformRefresh(app);
            return 0;

        case WM_MOUSEACTIVATE:
            return MA_NOACTIVATE;

        case WM_ERASEBKGND:
            return 1;

        case WM_MOUSEMOVE: {
            if (app->isResizing) {
                POINT pt;
                if (GetCursorPos(&pt)) {
                    int dxPx = pt.x - app->resizeStartMouseX;
                    if (app->config.dockSide == DOCK_RIGHT) dxPx = -dxPx;
                    int dxDip = (int)((float)dxPx / app->scale + (dxPx >= 0 ? 0.5f : -0.5f));
                    ApplyCardWidthDip(app, app->resizeStartWidthDip + dxDip, false);
                }
                return 0;
            }

            if (!app->trackingMouse) {
                TRACKMOUSEEVENT tme;
                tme.cbSize = sizeof(tme);
                tme.dwFlags = TME_LEAVE;
                tme.hwndTrack = hwnd;
                tme.dwHoverTime = 0;
                TrackMouseEvent(&tme);
                app->trackingMouse = true;
                app->pointerInside = true;
                EnsureAnimationTimer(app);
            }
            if (!app->paused && !app->targetVisible) {
                app->targetVisible = true;
                EnsureAnimationTimer(app);
            }

            int x = (int)(short)LOWORD(lParam);
            int y = (int)(short)HIWORD(lParam);
            HitResult hit = StageRenderer_HitTest(app, x, y);
            if (hit.zone != app->hoverHit.zone || hit.groupIndex != app->hoverHit.groupIndex) {
                app->hoverHit = hit;
                app->contentDirty = true;
                EnsureAnimationTimer(app);
            }
            return 0;
        }

        case WM_MOUSELEAVE:
            if (!app->isResizing) {
                app->trackingMouse = false;
                app->pointerInside = false;
                app->hoverHit.zone = HIT_NONE;
                app->hoverHit.groupIndex = -1;
                EnsureAnimationTimer(app);
            }
            return 0;

        case WM_SETCURSOR:
            if (LOWORD(lParam) == HTCLIENT) {
                LPCWSTR curId = IDC_ARROW;
                if (app->isResizing || app->hoverHit.zone == HIT_RESIZE_HANDLE) {
                    curId = IDC_SIZEWE;
                } else if (app->hoverHit.zone != HIT_NONE) {
                    curId = IDC_HAND;
                }
                SetCursor(LoadCursorW(NULL, curId));
                return TRUE;
            }
            break;

        case WM_MOUSEWHEEL: {
            short delta = GET_WHEEL_DELTA_WPARAM(wParam);
            if (LOWORD(wParam) & MK_CONTROL) {
                // Ctrl + Mouse Wheel smoothly resizes the Stage Manager cards!
                int stepDip = (delta > 0) ? 12 : -12;
                ApplyCardWidthDip(app, app->config.cardWidthDip + stepDip, true);
                return 0;
            }
            if (app->maxScrollY > 0.0f) {
                app->targetScrollY -= ((float)delta / 120.0f) * DipToPxF(app, 78.0f);
                if (app->targetScrollY < 0.0f) app->targetScrollY = 0.0f;
                if (app->targetScrollY > app->maxScrollY) app->targetScrollY = app->maxScrollY;
                EnsureAnimationTimer(app);
            }
            return 0;
        }

        case WM_LBUTTONDOWN: {
            int x = (int)(short)LOWORD(lParam);
            int y = (int)(short)HIWORD(lParam);
            app->pressHit = StageRenderer_HitTest(app, x, y);
            if (app->pressHit.zone == HIT_RESIZE_HANDLE) {
                POINT pt;
                GetCursorPos(&pt);
                app->isResizing = true;
                app->resizeStartMouseX = pt.x;
                app->resizeStartWidthDip = app->config.cardWidthDip;
                SetCapture(hwnd);
                EnsureAnimationTimer(app);
            }
            return 0;
        }

        case WM_LBUTTONUP: {
            if (app->isResizing) {
                app->isResizing = false;
                ReleaseCapture();
                Config_Save(&app->config);
                app->resizeHudUntilTick = GetTickCount64() + 750;
                EnsureAnimationTimer(app);
                app->pressHit.zone = HIT_NONE;
                app->pressHit.groupIndex = -1;
                return 0;
            }

            int x = (int)(short)LOWORD(lParam);
            int y = (int)(short)HIWORD(lParam);
            HitResult hit = StageRenderer_HitTest(app, x, y);
            bool shiftHeld = (GetKeyState(VK_SHIFT) & 0x8000) != 0;
            bool altHeld   = (GetKeyState(VK_MENU)  & 0x8000) != 0;

            if (hit.zone == app->pressHit.zone && hit.groupIndex == app->pressHit.groupIndex) {
                if (hit.zone == HIT_GROUP_CARD) {
                    if (altHeld && hit.groupIndex >= 0 && app->groups[hit.groupIndex].windowCount > 1) {
                        Stage_SplitGroup(app, hit.groupIndex);
                    } else if (shiftHeld) {
                        Stage_AddGroupToCurrentStage(app, hit.groupIndex);
                    } else {
                        Stage_SwitchToGroup(app, hit.groupIndex);
                    }
                    EnsureAnimationTimer(app);
                } else if (hit.zone == HIT_GROUP_SPLIT) {
                    Stage_SplitGroup(app, hit.groupIndex);
                    EnsureAnimationTimer(app);
                } else if (hit.zone == HIT_GROUP_ADD) {
                    Stage_AddGroupToCurrentStage(app, hit.groupIndex);
                    EnsureAnimationTimer(app);
                } else if (hit.zone == HIT_GROUP_CLOSE) {
                    Stage_CloseGroup(app, hit.groupIndex);
                    ScheduleRefresh(app);
                }
            }
            app->pressHit.zone = HIT_NONE;
            app->pressHit.groupIndex = -1;
            return 0;
        }

        case WM_CAPTURECHANGED:
            if (app->isResizing) {
                app->isResizing = false;
                Config_Save(&app->config);
                EnsureAnimationTimer(app);
            }
            return 0;

        case WM_MBUTTONUP: {
            int x = (int)(short)LOWORD(lParam);
            int y = (int)(short)HIWORD(lParam);
            HitResult hit = StageRenderer_HitTest(app, x, y);
            if (hit.zone == HIT_GROUP_CARD && hit.groupIndex >= 0) {
                Stage_CloseGroup(app, hit.groupIndex);
                ScheduleRefresh(app);
            }
            return 0;
        }

        case WM_RBUTTONUP: {
            int x = (int)(short)LOWORD(lParam);
            int y = (int)(short)HIWORD(lParam);
            HitResult hit = StageRenderer_HitTest(app, x, y);
            int grpIdx = (hit.zone == HIT_GROUP_CARD || hit.zone == HIT_GROUP_SPLIT ||
                          hit.zone == HIT_GROUP_ADD || hit.zone == HIT_GROUP_CLOSE)
                         ? hit.groupIndex : -1;
            POINT pt;
            GetCursorPos(&pt);
            ShowContextMenu(app, pt.x, pt.y, grpIdx);
            return 0;
        }

        case WM_TIMER:
            if (wParam == TIMER_ANIMATION) {
                StepAnimations(app);
            } else if (wParam == TIMER_EDGE_POLL) {
                PollScreenEdgeAndOverlap(app);
            } else if (wParam == TIMER_REFRESH_DEBOUNCE) {
                PerformRefresh(app);
            } else if (wParam == TIMER_LIVE_CAPTURE) {
                if (!app->paused && app->groupCount > 0 && !FlyAnim_IsAnyActive(app)) {
                    // Non-blocking async capture queued on background worker thread!
                    Stage_CaptureNextLiveWindow(app);
                }
            }
            return 0;

        case WM_MSB_SNAPSHOT_READY:
            if (Stage_ApplyReadySnapshot(app)) {
                app->contentDirty = true;
                if (app->animTimerRunning) {
                    // Let next animation tick present it smoothly
                } else if (!app->paused && app->slideProgress > 0.1f) {
                    StageRenderer_Present(app);
                }
            }
            return 0;

        case WM_HOTKEY:
            if (wParam == HOTKEY_TOGGLE_STAGE) {
                HandleCommand(app, IDM_TOGGLE_ENABLED);
            }
            return 0;

        case WM_MSB_TRAYICON:
            if (lParam == WM_RBUTTONUP || lParam == WM_CONTEXTMENU) {
                POINT pt;
                GetCursorPos(&pt);
                ShowContextMenu(app, pt.x, pt.y, -1);
            } else if (lParam == WM_LBUTTONUP || lParam == WM_LBUTTONDBLCLK) {
                HandleCommand(app, IDM_TOGGLE_ENABLED);
            }
            return 0;

        case WM_MSB_WAKEUP:
            app->paused = false;
            app->targetVisible = true;
            PerformRefresh(app);
            return 0;

        case WM_COMMAND:
            HandleCommand(app, LOWORD(wParam));
            return 0;

        case WM_DISPLAYCHANGE:
        case WM_SETTINGCHANGE:
            UpdateMonitorMetrics(app);
            StageRenderer_UpdateLayout(app);
            StageRenderer_Present(app);
            return 0;

        case WM_DESTROY:
            UnregisterHotKey(hwnd, HOTKEY_TOGGLE_STAGE);
            StopAnimationTimer(app);
            KillTimer(hwnd, TIMER_EDGE_POLL);
            KillTimer(hwnd, TIMER_REFRESH_DEBOUNCE);
            KillTimer(hwnd, TIMER_LIVE_CAPTURE);

            if (app->hookForeground) UnhookWinEvent(app->hookForeground);
            if (app->hookMinimize) UnhookWinEvent(app->hookMinimize);
            if (app->hookObject) UnhookWinEvent(app->hookObject);
            if (app->hookLocation) UnhookWinEvent(app->hookLocation);

            Stage_WorkerShutdown();

            if (app->trayAdded) {
                Shell_NotifyIconW(NIM_DELETE, &app->nid);
                app->trayAdded = false;
            }
            if (app->nid.hIcon) {
                DestroyIcon(app->nid.hIcon);
                app->nid.hIcon = NULL;
            }

            FlyAnim_Shutdown(app);
            Stage_FreeAll(app);
            PostQuitMessage(0);
            return 0;
    }
    return DefWindowProcW(hwnd, msg, wParam, lParam);
}

int WINAPI WinMain(HINSTANCE hInstance, HINSTANCE hPrevInstance, LPSTR lpCmdLine, int nCmdShow) {
    (void)hPrevInstance; (void)lpCmdLine; (void)nCmdShow;

    EnablePerMonitorDpiAwareness();

    HANDLE hMutex = CreateMutexW(NULL, TRUE, SINGLE_INSTANCE_MUTEX);
    if (hMutex && GetLastError() == ERROR_ALREADY_EXISTS) {
        HWND existing = FindWindowW(WND_CLASS_NAME, NULL);
        if (existing) PostMessageW(existing, WM_MSB_WAKEUP, 0, 0);
        CloseHandle(hMutex);
        return 0;
    }

    memset(&g_app, 0, sizeof(g_app));
    g_app.hInstance = hInstance;
    g_app.hoverHit.zone = HIT_NONE;
    g_app.hoverHit.groupIndex = -1;
    g_app.pressHit.zone = HIT_NONE;
    g_app.pressHit.groupIndex = -1;
    g_app.contextMenuGroupIdx = -1;
    g_app.nextCustomStageId = 1;

    Config_Load(&g_app.config);

    if (!StageRenderer_Init(&g_app)) {
        if (hMutex) CloseHandle(hMutex);
        return 1;
    }

    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof(wc));
    wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = WndProc;
    wc.hInstance = hInstance;
    wc.hCursor = LoadCursorW(NULL, IDC_ARROW);
    wc.lpszClassName = WND_CLASS_NAME;

    if (!RegisterClassExW(&wc)) {
        StageRenderer_Shutdown(&g_app);
        if (hMutex) CloseHandle(hMutex);
        return 1;
    }

    HWND hwnd = CreateWindowExW(
        WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        WND_CLASS_NAME,
        L"MacStageBar",
        WS_POPUP,
        0, 0, 260, 800,
        NULL, NULL, hInstance, NULL);

    if (!hwnd) {
        StageRenderer_Shutdown(&g_app);
        if (hMutex) CloseHandle(hMutex);
        return 1;
    }

    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }

    StageRenderer_Shutdown(&g_app);
    if (hMutex) CloseHandle(hMutex);
    return (int)msg.wParam;
}
