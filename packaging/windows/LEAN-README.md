# CppAppLab Windows x64 — external toolchain candidate

Install 64-bit Python 3.12 or newer and MSYS2 UCRT64. In the UCRT64 terminal install mingw-w64-ucrt-x86_64-gcc, mingw-w64-ucrt-x86_64-cmake, mingw-w64-ucrt-x86_64-ninja, mingw-w64-ucrt-x86_64-gtest and mingw-w64-ucrt-x86_64-gdb. The validated full candidate uses the frozen versions in packaging/windows/ucrt64-versions.json; other versions require validation.

Set CPPAPPLAB_PYTHON to the absolute path of the installed python.exe and CPPAPPLAB_UCRT64_ROOT to the absolute UCRT64 prefix (e.g. C:\msys64\ucrt64). Restart the terminal or Explorer session after changing user environment variables. Extract the entire ZIP to a writable ASCII path. Run CppAppLab.exe --verify-tools before starting. Double-click CppAppLab.exe to open the workbench. W2–W4 require real symlink capability; W5–W9 require Linux/WSL2. No automatic installation or system configuration changes.

This is a development candidate, not a public release or a verified external-toolchain distribution. Do not distribute before linked runtime and third-party asset review and actual extracted-package acceptance.
