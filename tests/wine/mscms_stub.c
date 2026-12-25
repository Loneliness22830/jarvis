/* Лише для Wine: там WcsCreateIccProfile не реалізовано. */
__declspec(dllexport) void* __stdcall GetColorProfileFromHandle(void){return 0;}
__declspec(dllexport) void* __stdcall CloseColorProfile(void){return 0;}
__declspec(dllexport) void* __stdcall WcsCreateIccProfile(void){return 0;}
__declspec(dllexport) void* __stdcall OpenColorProfileW(void){return 0;}
