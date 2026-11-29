/*
 * Small native Windows launcher. The installer renames the original launcher
 * to <name>.gta6-rpc-original.exe before copying this binary to <name>.exe.
 * It never changes the original executable's contents.
 */
#include <windows.h>
#include <wchar.h>

static void show_error(const wchar_t *message) {
    MessageBoxW(NULL, message, L"GTA VI Rich Presence", MB_OK | MB_ICONERROR);
}

static BOOL start(const wchar_t *path, wchar_t *command, const wchar_t *directory,
                  BOOL hidden) {
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process = {0};
    startup.cb = sizeof(startup);
    if (hidden) {
        startup.dwFlags = STARTF_USESHOWWINDOW;
        startup.wShowWindow = SW_HIDE;
    }
    if (!CreateProcessW(path, command, NULL, NULL, FALSE,
                        hidden ? CREATE_NO_WINDOW : 0, NULL, directory,
                        &startup, &process)) {
        return FALSE;
    }
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return TRUE;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_tail,
                    int show) {
    wchar_t self[MAX_PATH], root[MAX_PATH], original[MAX_PATH];
    wchar_t rpc[MAX_PATH], rpc_command[MAX_PATH + 3];
    wchar_t command[32768];
    wchar_t *slash, *dot, *name;
    size_t tail_length = wcslen(command_tail);
    (void)instance;
    (void)previous;
    (void)show;

    if (!GetModuleFileNameW(NULL, self, MAX_PATH) || wcslen(self) >= MAX_PATH - 1) {
        show_error(L"Could not find the launcher folder.");
        return 1;
    }
    slash = wcsrchr(self, L'\\');
    if (!slash) {
        show_error(L"Could not find the launcher folder.");
        return 1;
    }
    name = slash + 1;
    if (_wcsicmp(name, L"AconteseNvidia.exe") != 0 &&
        _wcsicmp(name, L"ScarlettPort.exe") != 0) {
        show_error(L"This launcher is not supported.");
        return 1;
    }
    wcscpy(root, self);
    root[slash - self] = L'\0';
    wcscpy(original, self);
    dot = wcsrchr(original, L'.');
    if (!dot || (dot - original) + wcslen(L".gta6-rpc-original.exe") >= MAX_PATH) {
        show_error(L"The launcher path is too long.");
        return 1;
    }
    wcscpy(dot, L".gta6-rpc-original.exe");
    if (GetFileAttributesW(original) == INVALID_FILE_ATTRIBUTES) {
        show_error(L"The original launcher was not found. Reinstall the Rich Presence "
                   L"or restore the original launcher executable.");
        return 1;
    }

    if (wcslen(root) + wcslen(L"\\gta6-rpc\\gta6-rpc.exe") < MAX_PATH) {
        wsprintfW(rpc, L"%s\\gta6-rpc\\gta6-rpc.exe", root);
        if (GetFileAttributesW(rpc) != INVALID_FILE_ATTRIBUTES) {
            wsprintfW(rpc_command, L"\"%s\"", rpc);
            start(rpc, rpc_command, root, TRUE);
        }
    }

    if (wcslen(original) + tail_length + 4 >= sizeof(command) / sizeof(command[0])) {
        show_error(L"Launcher command line is too long.");
        return 1;
    }
    wsprintfW(command, L"\"%s\" %s", original, command_tail);
    if (!start(original, command, root, FALSE)) {
        show_error(L"Could not start the original launcher. Check whether antivirus "
                   L"software has blocked it.");
        return 1;
    }
    return 0;
}
