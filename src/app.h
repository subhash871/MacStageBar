#ifndef MAC_STAGE_BAR_APP_H
#define MAC_STAGE_BAR_APP_H

#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif

#include <windows.h>
#include <dwmapi.h>
#include <shellapi.h>
#include <stdbool.h>
#include <stdint.h>

#ifndef DWMWA_CLOAKED
#define DWMWA_CLOAKED 14
#endif
#ifndef DWMWA_EXTENDED_FRAME_BOUNDS
#define DWMWA_EXTENDED_FRAME_BOUNDS 9
#endif
#ifndef PW_RENDERFULLCONTENT
#define PW_RENDERFULLCONTENT 2
#endif

#define MAX_TRACKED_WINDOWS 64
#define MAX_STAGE_GROUPS    24
#define MAX_GROUP_WINDOWS   8
#define MAX_VISIBLE_SLOTS   5

// Thumbnail capture resolution (crisp on 4K DPI while blazing fast to perspective-warp)
#define THUMB_CAP_W 340
#define THUMB_CAP_H 216

// Custom window messages
#define WM_MSB_TRAYICON       (WM_APP + 1)
#define WM_MSB_WAKEUP         (WM_APP + 2)
#define WM_MSB_SNAPSHOT_READY (WM_APP + 3)

// Hotkey IDs
#define HOTKEY_TOGGLE_STAGE 1001

// Timers
#define TIMER_ANIMATION        1
#define TIMER_EDGE_POLL        2
#define TIMER_REFRESH_DEBOUNCE 3
#define TIMER_LIVE_CAPTURE     4

// Resizable Stage Manager card width bounds (in DIPs)
#define CARD_WIDTH_MIN_DIP 110
#define CARD_WIDTH_MAX_DIP 280
#define CARD_WIDTH_DEF_DIP 166

// Menu command IDs
#define IDM_TOGGLE_ENABLED     2001
#define IDM_HIDE_SMART         2002
#define IDM_HIDE_NEVER         2003
#define IDM_HIDE_ALWAYS        2004
#define IDM_TOGGLE_SINGLE_FOCUS 2005
#define IDM_TOGGLE_GROUP_BY_APP 2006
#define IDM_TOGGLE_3D_TILT     2007
#define IDM_TOGGLE_HIDE_ACTIVE 2008
#define IDM_DOCK_LEFT          2010
#define IDM_DOCK_RIGHT         2011
#define IDM_THEME_DARK         2012
#define IDM_THEME_LIGHT        2013
#define IDM_RESTORE_ALL        2014
#define IDM_SHOW_DESKTOP       2015
#define IDM_AUTOSTART          2016
#define IDM_SIZE_SMALL         2020
#define IDM_SIZE_MEDIUM        2021
#define IDM_SIZE_LARGE         2022
#define IDM_SIZE_XLARGE        2023
#define IDM_SIZE_INC           2024
#define IDM_SIZE_DEC           2025
#define IDM_SPLIT_GROUP        2026
#define IDM_SPLIT_ACTIVE_STAGE 2027
#define IDM_EXIT               2099

typedef enum {
    DOCK_LEFT = 0,
    DOCK_RIGHT = 1
} DockSide;

typedef enum {
    THEME_DARK = 0,
    THEME_LIGHT = 1
} ThemeMode;

typedef enum {
    HIDE_SMART = 0,   // Authentic macOS: auto-hide only when active window overlaps strip
    HIDE_NEVER = 1,   // Always floating visible
    HIDE_ALWAYS = 2   // Always hidden until cursor touches screen edge
} AutoHideMode;

typedef struct {
    DockSide dockSide;
    ThemeMode theme;
    AutoHideMode hideMode;
    bool stageFocusMode;   // true = true macOS Stage Manager (minimize other groups on switch)
    bool groupByApp;       // true = group same-exe windows into one stacked Stage card
    bool enable3DTilt;     // true = authentic macOS 3D perspective card tilt
    bool hideActiveInStrip;// true = active Stage lives in center, excluded from left strip
    int cardWidthDip;      // user-resizable card width in DIPs [CARD_WIDTH_MIN_DIP..CARD_WIDTH_MAX_DIP]
} AppConfig;

// Cached window preview bitmap (32bpp BGRA premultiplied/opaque pixel buffer)
typedef struct {
    HWND hwnd;
    DWORD pid;
    wchar_t title[256];
    wchar_t appName[128];
    wchar_t exeKey[128];      // lowercase exe filename for grouping
    HICON icon;
    void* gdipIconBitmap;     // GpBitmap* (32bpp ARGB)
    bool isMinimized;
    bool isActive;
    int customStageId;        // >0 if user combined multiple apps onto one Stage

    // Cached downscaled window visual snapshot (BGRA, top-down)
    DWORD* thumbPixels;
    int thumbW;
    int thumbH;
    bool hasSnapshot;
    ULONGLONG lastCaptureTick;

    // Pre-rendered 3D tilted card + soft shadow GpBitmap* cache (eliminates per-frame software shader!)
    void* bakedCardBitmap;
    int bakedW;
    int bakedH;
    int bakedTheme;
    bool bakedTilt;
    int bakedDockSide;
    bool bakedHadSnap;
    bool bakedDirty;

    // Last known visible screen rectangle (for smooth minimize-to-stage fly animation)
    RECT lastScreenRect;
    bool hasScreenRect;
    ULONGLONG lastTuckedTick; // MRU timestamp when minimized / tucked to stage strip
} TrackedWindow;

// A macOS Stage Group rendered as one floating 3D stacked card slot
typedef struct {
    wchar_t groupKey[128];
    wchar_t displayTitle[256];
    wchar_t appName[128];
    int windowIndices[MAX_GROUP_WINDOWS]; // indices into AppState::windows[]
    int windowCount;
    bool isActiveGroup;
    bool allMinimized;
    ULONGLONG lastTuckedTick;

    // Layout & animation state
    RECT hitRect;
    RECT cardBounds;
    RECT splitBtnRect;
    RECT addBtnRect;
    RECT closeBtnRect;
    float hoverAnim;     // [0..1] smooth hover expansion & un-tilt
    float curY;          // smooth vertical layout interpolation
    bool curYInit;
} StageGroup;

typedef enum {
    HIT_NONE = 0,
    HIT_GROUP_CARD,
    HIT_GROUP_SPLIT,
    HIT_GROUP_ADD,
    HIT_GROUP_CLOSE,
    HIT_RESIZE_HANDLE
} HitZone;

typedef struct {
    HitZone zone;
    int groupIndex;
} HitResult;

#define FLY_SLOT_MINIMIZE 0
#define FLY_SLOT_RESTORE  1
#define FLY_SLOT_COUNT    2

typedef struct {
    HWND overlayHwnd;
    HWND targetHwnd;
    wchar_t groupKey[128];
    bool active;
    bool isRestore;          // false = shrink into strip, true = fly out from strip onto screen
    bool restoreCommitted;   // for isRestore: real window restored underneath for seamless fade handoff
    RECT fromRect;
    RECT toRect;
    ULONGLONG startTick;
    DWORD durationMs;
    DWORD* pixels;
    int pixW;
    int pixH;
    void* iconBitmap;
    HICON iconCopy;

    // Group windows to restore on landing (for multi-window Stage Group fly-out)
    HWND pendingRestoreHwnds[MAX_GROUP_WINDOWS];
    int pendingRestoreCount;
} FlySlot;

typedef struct {
    HWND hwnd;
    HINSTANCE hInstance;
    AppConfig config;

    // DPI & monitor metrics
    UINT dpi;
    float scale;
    RECT workArea;
    int stripWidth;
    int stripHeight;
    int stripY;

    // Visibility & smooth glide animation [0.0 = tucked off edge, 1.0 = floating in view]
    bool paused;
    bool targetVisible;
    bool overlapHidden;
    float slideProgress;
    ULONGLONG mouseLeaveTick;
    ULONGLONG peekUntilTick; // Temporarily reveal strip when a window minimizes into it
    bool trackingMouse;
    bool pointerInside;

    // Dual concurrent flying animation slots (simultaneous minimize-in & restore-out!)
    FlySlot flySlots[FLY_SLOT_COUNT];

    // Scroll state (when > MAX_VISIBLE_SLOTS groups exist)
    float scrollY;
    float targetScrollY;
    float maxScrollY;

    // Tracked windows & Stage Groups
    TrackedWindow windows[MAX_TRACKED_WINDOWS];
    int windowCount;

    StageGroup groups[MAX_STAGE_GROUPS];
    int groupCount;

    HWND lastActiveAppHwnd;
    int activeStageId;
    int nextCustomStageId;
    int roundRobinCaptureIdx;

    // Interaction
    HitResult hoverHit;
    HitResult pressHit;
    int contextMenuGroupIdx; // group under cursor when right-clicking a card

    // Interactive strip resize state
    RECT resizeHandleRect;
    bool isResizing;
    int resizeStartMouseX;
    int resizeStartWidthDip;
    float resizeHandleAlpha;
    ULONGLONG resizeHudUntilTick;

    // WinEvent hooks
    HWINEVENTHOOK hookForeground;
    HWINEVENTHOOK hookObject;
    HWINEVENTHOOK hookMinimize;
    HWINEVENTHOOK hookLocation;

    // System tray
    NOTIFYICONDATAW nid;
    bool trayAdded;

    // Timers & high-precision animation timing
    bool animTimerRunning;
    bool refreshPending;
    bool contentDirty;       // true = need full bitmap repaint; false = slide-only GPU move!
    LARGE_INTEGER qpcFreq;
    LARGE_INTEGER lastAnimQpc;

    // GDI+
    ULONG_PTR gdipToken;
} AppState;

static inline int DipToPx(const AppState* app, int dip) {
    return (int)(dip * app->scale + 0.5f);
}

static inline float DipToPxF(const AppState* app, float dip) {
    return dip * app->scale;
}

// Config API
void Config_Load(AppConfig* cfg);
void Config_Save(const AppConfig* cfg);
bool Config_IsAutoStartEnabled(void);
void Config_SetAutoStart(bool enable);

// Stage Manager & Async Snapshot Worker API
void Stage_WorkerInit(AppState* app);
void Stage_WorkerShutdown(void);
void Stage_RequestAsyncCapture(HWND hwnd);
bool Stage_ApplyReadySnapshot(AppState* app);
void Stage_UpdateSingleWindowTitle(AppState* app, HWND hwnd);
void Stage_Refresh(AppState* app);
void Stage_FreeAll(AppState* app);
void Stage_CaptureWindowSnapshot(TrackedWindow* tw);
void Stage_CaptureNextLiveWindow(AppState* app);
void Stage_SwitchToGroup(AppState* app, int groupIndex);
void Stage_AddGroupToCurrentStage(AppState* app, int groupIndex);
void Stage_SplitGroup(AppState* app, int groupIndex);
void Stage_SplitActiveStage(AppState* app);
bool Stage_HasMergedActiveStage(const AppState* app);
void Stage_CloseGroup(AppState* app, int groupIndex);
void Stage_RestoreAllWindows(AppState* app);
void Stage_ShowDesktop(void);
bool Stage_DoesActiveWindowOverlapStrip(const AppState* app);
void Stage_OnWindowMinimized(AppState* app, HWND minimizedHwnd);
void Stage_UpdateWindowScreenRect(AppState* app, HWND hwnd);
void Stage_CommitPendingRestore(AppState* app, const HWND* hwnds, int count);

// Dual flying animation overlay API (minimize-into-strip & restore-onto-screen)
bool FlyAnim_Init(AppState* app);
void FlyAnim_Shutdown(AppState* app);
void FlyAnim_Start(AppState* app, int slotIdx, const TrackedWindow* tw, const wchar_t* groupKey,
                   RECT fromRect, RECT toRect, bool isRestore,
                   const HWND* restoreHwnds, int restoreCount);
bool FlyAnim_StepAll(AppState* app);
bool FlyAnim_IsAnyActive(const AppState* app);
bool FlyAnim_IsOverlayHwnd(const AppState* app, HWND hwnd);
bool FlyAnim_IsGroupInFlight(const AppState* app, const wchar_t* groupKey);
void FlyAnim_CancelSlot(AppState* app, int slotIdx);

// 3D Perspective Layered Renderer API
bool StageRenderer_Init(AppState* app);
void StageRenderer_Shutdown(AppState* app);
void StageRenderer_UpdateLayout(AppState* app);
HitResult StageRenderer_HitTest(const AppState* app, int x, int y);
void StageRenderer_Present(AppState* app);
void StageRenderer_MoveSlideOnly(AppState* app);
void* StageRenderer_CreateBitmapFromHIcon(HICON hIcon);
void StageRenderer_DestroyBitmap(void* bmp);
void* StageRenderer_BakeRoundedCardBitmap(const DWORD* pixels, int pw, int ph,
                                          int outW, int outH, bool isDark);

#endif // MAC_STAGE_BAR_APP_H
