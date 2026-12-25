/* Jarvis.exe: запускає вбудований Python у цьому ж процесі,
   щоб у диспетчері завдань і в дозволах на мікрофон було видно "Jarvis". */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

typedef int (*Py_Main_t)(int, wchar_t **);

static int fail(const wchar_t *msg) {
    MessageBoxW(NULL, msg, L"Jarvis", MB_ICONERROR | MB_OK);
    return 1;
}

int WINAPI wWinMain(HINSTANCE h, HINSTANCE p, PWSTR cmd, int show) {
    wchar_t dir[MAX_PATH * 4], dll[MAX_PATH * 4], rt[MAX_PATH * 4];
    DWORD n = GetModuleFileNameW(NULL, dir, MAX_PATH * 4 - 64);
    if (!n) return fail(L"Не вдалося визначити папку програми.");
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    _snwprintf(rt, MAX_PATH * 4, L"%ls\\runtime", dir);
    _snwprintf(dll, MAX_PATH * 4, L"%ls\\python312.dll", rt);

    /* не підхоплювати чужі DLL з поточної папки, але бачити runtime */
    SetDllDirectoryW(rt);
    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!py) return fail(L"Пошкоджена інсталяція: не знайдено runtime\\python312.dll.\n"
                         L"Встановіть Jarvis ще раз.");
    Py_Main_t Py_Main = (Py_Main_t)(void *)GetProcAddress(py, "Py_Main");
    if (!Py_Main) return fail(L"Пошкоджена інсталяція: python312.dll не підходить.");

    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    wchar_t **args = (wchar_t **)calloc(argc + 4, sizeof(wchar_t *));
    args[0] = argv[0];
    args[1] = L"-m";
    args[2] = L"jarvis";
    for (int i = 1; i < argc; i++) args[i + 2] = argv[i];
    return Py_Main(argc + 2, args);
}
