# Third-party runtime notices for the lean Windows package

CppAppLab project-owned code and documentation are licensed under the repository MIT License. That license does not replace notices for third-party runtime components.

## What is in this package

- `CppAppLab.exe` is a native launcher linked with GCC's static runtime.
- The launcher PE import table contains Windows system/API-set imports and does not import `libgcc`, `libstdc++` or `libwinpthread` DLLs.
- `bin/cppapplab.exe` dynamically imports `libgcc_s_seh-1.dll` and `libstdc++-6.dll`. These DLLs are not included in the lean ZIP; the user installs the matching MSYS2 UCRT64 toolchain and the launcher adds that selected prefix to its process PATH.
- The included notices were copied byte-for-byte from the exact frozen full CI candidate used to derive this lean candidate. Their source paths and SHA-256 values are recorded in `provenance/linked-runtime-review.json`.

## Included notice texts

- `third_party_licenses/GCC-Runtime-Library-Exception-3.1.txt`
- `third_party_licenses/GPL-3.0.txt`
- `third_party_licenses/MinGW-w64-runtime-notices.txt`
- `third_party_licenses/MinGW-w64-COPYING.txt`
- `third_party_licenses/MinGW-w64-CRT-COPYING.txt`
- `third_party_licenses/Winpthreads-COPYING.txt`

The MinGW-w64 runtime notice is intentionally retained in full; it states that some or all component notices may apply to binaries built with this runtime. The GCC Runtime Library Exception is included alongside the GPL text. The exact binary imports, frozen package versions, notice source paths and hashes are recorded in the provenance JSON.

## Review status

Notice inclusion and byte identity are engineering-verified. This file is not a legal opinion and does not claim that every possible static-link component or source obligation has received legal approval. The final public-release review must confirm the exact link inputs, applicable notices, source/exception scope, and course-material provenance. Do not remove or replace these notices when redistributing the package.
