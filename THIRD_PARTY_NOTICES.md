# Third-party runtime notices for the lean Windows package

CppAppLab project-owned code and documentation are licensed under the repository MIT License. That license does not replace notices for third-party runtime components.

## What is in this package

- `CppAppLab.exe` is a native launcher linked with GCC's static runtime (`-municode -static`).
- Its PE import table contains Windows KERNEL32 and Windows API-set CRT imports; it does not dynamically import `libgcc`, `libstdc++`, or `libwinpthread` DLLs.
- `bin/cppapplab.exe` dynamically imports `libgcc_s_seh-1.dll` and `libstdc++-6.dll`. These DLLs are not included in the lean ZIP; the user installs the matching MSYS2 UCRT64 toolchain and the launcher adds that selected prefix to its child process PATH.

## Included notice texts

- `third_party_licenses/GCC-Runtime-Library-Exception-3.1.txt`
- `third_party_licenses/GPL-3.0.txt`
- `third_party_licenses/MinGW-w64-runtime-notices.txt`
- `third_party_licenses/MinGW-w64-COPYING.txt`
- `third_party_licenses/MinGW-w64-CRT-COPYING.txt`
- `third_party_licenses/Winpthreads-COPYING.txt`

The six notice files were copied byte-for-byte from the exact frozen full CI candidate and are pinned to SHA-256 values in `provenance/linked-runtime-review.json`. The MinGW-w64 notice text is retained in full. The runtime import inventory and exact versions are recorded in that provenance JSON.

## Review scope

The actual PE import table and package contents were inspected. The lean package distributes two PE files and no runtime DLLs or toolchain. The root launcher statically links GCC runtime code; the teaching engine uses external UCRT64 runtime DLLs. This is an engineering dependency/notice review, not legal advice or a legal opinion. Keep all included notice files when redistributing the package.
