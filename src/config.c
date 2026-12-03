#include "app.h"
#include <stdio.h>

static void GetConfigPath(wchar_t* outPath, DWORD maxLen) {
    GetModuleFileNameW(NULL, outPath, maxLen);
    wchar_t* slash = wcsrchr(outPath, L'\\');
    if (slash) {
        *(slash + 1) = L'\0';
    } else {
        outPath[0] = L'\0';
    }
    wcsncat(outPath, L"MacStageBar.ini", maxLen - wcslen(outPath) - 1);
}

void Config_Load(AppConfig* cfg) {
    // Authentic macOS Stage Manager defaults!
    cfg->dockSide = DOCK_LEFT;
    cfg->theme = THEME_DARK;
    cfg->hideMode = HIDE_SMART;
    cfg->stageFocusMode = true;
    cfg->groupByApp = true;
    cfg->enable3DTilt = true;
    cfg->hideActiveInStrip = true;
    cfg->cardWidthDip = CARD_WIDTH_DEF_DIP;

    wchar_t path[MAX_PATH];
    GetConfigPath(path, MAX_PATH);

    int dock = GetPrivateProfileIntW(L"StageManager", L"DockSide", 0, path);
    int theme = GetPrivateProfileIntW(L"StageManager", L"Theme", 0, path);
    int hideMode = GetPrivateProfileIntW(L"StageManager", L"HideMode", 0, path);
    int stageFocus = GetPrivateProfileIntW(L"StageManager", L"StageFocusMode", 1, path);
    int groupByApp = GetPrivateProfileIntW(L"StageManager", L"GroupByApp", 1, path);
    int tilt3D = GetPrivateProfileIntW(L"StageManager", L"Enable3DTilt", 1, path);
    int hideActive = GetPrivateProfileIntW(L"StageManager", L"HideActiveInStrip", 1, path);
    int cardW = GetPrivateProfileIntW(L"StageManager", L"CardWidthDip", CARD_WIDTH_DEF_DIP, path);

    cfg->dockSide = (dock == 1) ? DOCK_RIGHT : DOCK_LEFT;
    cfg->theme = (theme == 1) ? THEME_LIGHT : THEME_DARK;
    if (hideMode >= 0 && hideMode <= 2) cfg->hideMode = (AutoHideMode)hideMode;
    cfg->stageFocusMode = (stageFocus != 0);
    cfg->groupByApp = (groupByApp != 0);
    cfg->enable3DTilt = (tilt3D != 0);
    cfg->hideActiveInStrip = (hideActive != 0);
    if (cardW < CARD_WIDTH_MIN_DIP) cardW = CARD_WIDTH_MIN_DIP;
    if (cardW > CARD_WIDTH_MAX_DIP) cardW = CARD_WIDTH_MAX_DIP;
    cfg->cardWidthDip = cardW;
}

void Config_Save(const AppConfig* cfg) {
    wchar_t path[MAX_PATH];
    GetConfigPath(path, MAX_PATH);

    wchar_t buf[32];
    swprintf(buf, 32, L"%d", (int)cfg->dockSide);
    WritePrivateProfileStringW(L"StageManager", L"DockSide", buf, path);

    swprintf(buf, 32, L"%d", (int)cfg->theme);
    WritePrivateProfileStringW(L"StageManager", L"Theme", buf, path);

    swprintf(buf, 32, L"%d", (int)cfg->hideMode);
    WritePrivateProfileStringW(L"StageManager", L"HideMode", buf, path);

    swprintf(buf, 32, L"%d", cfg->stageFocusMode ? 1 : 0);
    WritePrivateProfileStringW(L"StageManager", L"StageFocusMode", buf, path);

    swprintf(buf, 32, L"%d", cfg->groupByApp ? 1 : 0);
    WritePrivateProfileStringW(L"StageManager", L"GroupByApp", buf, path);

    swprintf(buf, 32, L"%d", cfg->enable3DTilt ? 1 : 0);
    WritePrivateProfileStringW(L"StageManager", L"Enable3DTilt", buf, path);

    swprintf(buf, 32, L"%d", cfg->hideActiveInStrip ? 1 : 0);
    WritePrivateProfileStringW(L"StageManager", L"HideActiveInStrip", buf, path);

    swprintf(buf, 32, L"%d", cfg->cardWidthDip);
    WritePrivateProfileStringW(L"StageManager", L"CardWidthDip", buf, path);
}

static const wchar_t* RUN_KEY = L"Software\\Microsoft\\Windows\\CurrentVersion\\Run";
static const wchar_t* APP_VALUE_NAME = L"MacStageBar";

bool Config_IsAutoStartEnabled(void) {
    HKEY hKey = NULL;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, RUN_KEY, 0, KEY_READ, &hKey) != ERROR_SUCCESS) {
        return false;
    }
    DWORD type = 0, size = 0;
    LONG res = RegQueryValueExW(hKey, APP_VALUE_NAME, NULL, &type, NULL, &size);
    RegCloseKey(hKey);
    return (res == ERROR_SUCCESS && type == REG_SZ && size > 0);
}

void Config_SetAutoStart(bool enable) {
    HKEY hKey = NULL;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, RUN_KEY, 0, KEY_WRITE, &hKey) != ERROR_SUCCESS) {
        return;
    }
    if (enable) {
        wchar_t exePath[MAX_PATH];
        GetModuleFileNameW(NULL, exePath, MAX_PATH);
        wchar_t quoted[MAX_PATH + 4];
        swprintf(quoted, MAX_PATH + 4, L"\"%ls\"", exePath);
        RegSetValueExW(hKey, APP_VALUE_NAME, 0, REG_SZ,
                       (const BYTE*)quoted, (DWORD)((wcslen(quoted) + 1) * sizeof(wchar_t)));
    } else {
        RegDeleteValueW(hKey, APP_VALUE_NAME);
    }
    RegCloseKey(hKey);
}
