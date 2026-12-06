# R1 external-toolchain release track

Owner approved dual delivery: prioritize a lean native EXE package, retain the full portable candidate without public redistribution until its review is complete.

Baseline de704809385d4984debf4cc28332f95f28e951ce: all three main workflows passed. MIT covers project-owned code only.

Lean package must contain the native launcher, engine, existing course and web assets, MIT notice and applicable linked-runtime notices. Do not include the MSYS2 toolchain or Python distribution. Require installed Python and UCRT64 tools; use explicit CPPAPPLAB_PYTHON and CPPAPPLAB_UCRT64_ROOT, validate real compile/link/run and dependency versions. Preserve full candidate behavior and existing learning contracts.

Pending: external CLI wrapper, package builder and exact allowlist, linked runtime and embedded third-party asset license review (static GCC runtime is not automatically exempt), dependency diagnostics including GoogleTest, actual relocated EXE browser and course regression, full candidate regression, immutable release pipeline and asset checks. No public release before these gates. This initial implementation is not a tested lean package.

## Implementation increment

The external profile requires explicit absolute Python and UCRT64 paths, Python >=3.12 and GCC 16.2.0, isolates Python startup with -I, checks GTest, uses the same sysroot and engine, and labels external compiler evidence separately from bundled evidence. Other installed versions are not claimed compatible. The lean archive and extracted acceptance must pass independently; linked runtime review remains pending.


## Actual lean package audit — 2026-12-06

### Bound engineering evidence

- PR #106 frozen head: `4c27052957fe1f45001c04f72ef05d9ad8e465a2`; the candidate CI checkout/merge commit is `012afe2971f9c70994f2cac3242ede21b97da3b1`.
- Windows portable candidate run: [47623725176](https://github.com/clonetimer/CppAppLab/actions/runs/47623725176); lean artifact [15977410098](https://github.com/clonetimer/CppAppLab/actions/runs/47623725176/artifacts/15977410098).
- Inner lean ZIP: 1,240,116 bytes, 467 payload files plus manifest; SHA-256 `b5b54b7ba0d9c2b3467b6a550bda11e446a7e1fcad803afe203832e65e37258c`. Outer CI artifact: 1,581,389 bytes, SHA-256 `a2d68ab68b3e52333cb38161e545c31eec0abd385182c1ee3021dacedb93bbda`. ZIP CRC passes; all 467 payload paths, byte counts and SHA-256 values match `package-manifest.json`.
- The archive contains exactly two PE binaries (`CppAppLab.exe`, `bin/cppapplab.exe`), no DLL, Python runtime, GCC/CMake/Ninja/GDB/GoogleTest distribution, archive, font or image payload. The tracked payload consists of source, text, course, web UI/server and CMake files.
- Actual acceptance: Windows classic native 101/101, modern C++ fixed variants 20/20, modern editable projects 15/15, native HTTP 101/101, and Chromium browser edit/save/build/run/check/next-course unlock PASS. Both Ubuntu 22.04 and 24.04 source exchange PASS. These are CI engineering results, not ordinary-user or human-learning sign-off.

### PE dependency and runtime finding

- The root launcher is built with `-municode -static`. Its inspected PE imports are KERNEL32 and Windows API-set CRT imports; it has no dynamic `libgcc`, `libstdc++` or `libwinpthread` import. Static runtime content still requires notice review.
- The learning engine imports `libgcc_s_seh-1.dll` and `libstdc++-6.dll`, in addition to Windows system/API-set imports. Neither DLL is shipped in the lean archive. The launcher configures the selected external UCRT64 `bin` directory on PATH; users must install the documented MSYS2 UCRT64 toolchain.
- GCC Runtime Library Exception 3.1 can permit conveying eligible target code combined with covered GCC runtime code under terms consistent with the independent modules; it does not grant a general exemption for unrelated third-party components. Review the exact runtime notices in the build inputs and include the required MinGW-w64 static-runtime notice in the lean package before publication. References: [GNU GCC Runtime Library Exception FAQ](https://www.gnu.org/licenses/gcc-exception-3.1-faq.html), [GNU libstdc++ license](https://gcc.gnu.org/onlinedocs/gcc-13.4.0/libstdc++/manual/manual/license.html), [MinGW-w64 runtime notice](https://github.com/msys2-contrib/mingw-w64/blob/master/COPYING.MinGW-w64-runtime/COPYING.MinGW-w64-runtime.txt).
- The old full-portable audit's 63 binary packages / 59 source groups and 14 package-owned-notice queue describe the full bundle, not binaries shipped by this lean archive. Do not carry that full-bundle finding over as if those packages were included in the lean ZIP.

### Course-material rights gate — unresolved

The repository's `course/README.md` explicitly states that the original `快速C++` material is the source for the W1–W8 sequence; W8-D4 also explicitly identifies the supplied `快速C++` D4 section as its source. The Library contains the user-uploaded `快速C++.md` (898,213 bytes, uploaded 2026-11-09). The source file has no author, copyright, or redistribution-license statement found by text search. No retrieved record establishes ownership, permission to adapt, or permission to publicly redistribute it.

The project-owner MIT decision applies to CppAppLab's own code and documentation; it cannot by itself relicense third-party source material or derivative course content. **Do not publish the course-bearing lean ZIP until the source-material rights are confirmed.** If the user owns/controls the rights or has explicit adaptation and redistribution permission, record that provenance/permission and its scope. Otherwise remove or replace the derived W1–W8 material before public distribution and rerun package acceptance.

### Remaining publication gates

1. Confirm rights to adapt and publicly redistribute the supplied `快速C++` source and derivative W1–W8 lessons.
2. Add the exact MinGW-w64 static-runtime and GCC runtime notices required by the actual link inputs; verify the two PE files and their runtime provenance.
3. Record a lean-specific component/asset disposition, distinct from the full portable package audit.
4. Rebuild the lean ZIP from the final approved source, re-run the extracted EXE acceptance and checksum verification.
5. Only then mark PR #106 ready, merge main and create the immutable prerelease. Windows 10/11 ordinary-user validation remains separate.
