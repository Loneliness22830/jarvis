/* Лише для Wine на серверних процесорах: Linux дає AMX тільки процесам, які про це попросили. */
#include <unistd.h>
#include <sys/syscall.h>
__attribute__((constructor)) static void ask(void) { syscall(SYS_arch_prctl, 0x1023, 18); }
