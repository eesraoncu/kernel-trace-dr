@echo off
rem Builds every Bug Zoo scenario for x86_64 on Windows.
rem Run from this folder after: %USERPROFILE%\qnx800\qnxsdp-env.bat
setlocal
set OUT=build\x86_64
if not exist %OUT% mkdir %OUT%

for %%S in (priority_inversion deadline_miss ipc_chain) do (
    echo Building %%S_bug
    qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -std=gnu11 -o %OUT%\%%S_bug %%S\%%S.c || goto :fail
    echo Building %%S_fixed
    qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -std=gnu11 -DKTD_FIXED -o %OUT%\%%S_fixed %%S\%%S.c || goto :fail
)
echo.
echo All Bug Zoo binaries are in %OUT%
exit /b 0

:fail
echo Build failed.
exit /b 1
