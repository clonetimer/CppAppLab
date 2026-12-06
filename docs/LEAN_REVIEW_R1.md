# CppAppLab R1 lean distribution — final engineering review

**Review date:** 2026-12-06  
**PR:** [#106](https://github.com/clonetimer/CppAppLab/pull/106)  
**Frozen PR head:** `6d8a29cf7566eeef44fa25add5ebd5dd5afeb79d`  
**Base/main:** `de704809385d4984debf4cc28332f95f28e951ce`

## 1. Bound CI and artifact evidence

The candidate checkout is GitHub's merge-test commit `d28dce280b2333894f1d549f73e49a4f1c7fa4c3`, with parents exactly the frozen base and frozen PR head above.

- [Windows portable candidate](https://github.com/clonetimer/CppAppLab/actions/runs/47635374767) — PASS.
- [Windows native foundation](https://github.com/clonetimer/CppAppLab/actions/runs/47635374779) — PASS.
- [Primary CppAppLab CI](https://github.com/clonetimer/CppAppLab/actions/runs/47635374873) — PASS.
- Main-base push workflows for the same head also passed: [CI](https://github.com/clonetimer/CppAppLab/actions/runs/47635369365), [native foundation](https://github.com/clonetimer/CppAppLab/actions/runs/47635369396).

The Windows portable workflow uploaded:
- Lean candidate artifact [15981811937](https://github.com/clonetimer/CppAppLab/actions/runs/47635374767/artifacts/15981811937).
- Full portable candidate artifact [15981882236](https://github.com/clonetimer/CppAppLab/actions/runs/47635374767/artifacts/15981882236).
- Acquisition replay [15981539028](https://github.com/clonetimer/CppAppLab/actions/runs/47635374767/artifacts/15981539028).
- Windows-to-Ubuntu source exchange evidence [15981539014](https://github.com/clonetimer/CppAppLab/actions/runs/47635374767/artifacts/15981539014).
- Exact-version redistribution evidence [15981504976](https://github.com/clonetimer/CppAppLab/actions/runs/47635374767/artifacts/15981504976).

The actual downloaded outer GitHub artifact ZIP is 1,613,727 bytes with SHA-256:
`1fe84bee4ed5d4fe296bd27ac1ff05702af496a9ff4beb44936502f929c2b03c`.

The inner learner ZIP is 1,271,839 bytes with SHA-256:
`a5d70db05751c0ece08f95f2a60cc4f54b8a32faf14be3e722494f8605f51683`.

ZIP CRC passes. The inner package contains 477 payload files plus `package-manifest.json`; all 477 file byte counts and SHA-256 values match. No case-insensitive duplicate paths exist. The package manifest binds the package to candidate merge-test commit `d28dce280b2333894f1d549f73e49a4f1c7fa4c3`.

## 2. Actual extracted EXE and teaching acceptance

The acceptance runs against the extracted root `CppAppLab.exe`, using the explicit external Python/UCRT64 profile.

| Acceptance | Result |
|---|---:|
| Five native Windows courses | 101/101 |
| C++20/23 fixed experiments | 20/20 |
| Modern editable projects | 15/15 |
| Native HTTP formal contracts | 101/101 |
| External Python/UCRT64 missing-dependency diagnostics | PASS |
| System-only PATH and relocated working directory | PASS |
| Real C++17 compile/link/run probe | PASS |
| Restart/resume/stale/port-conflict/owned shutdown | PASS |
| Chromium edit/save/build/run/check/next-course unlock | PASS |
| Ubuntu 22.04 source exchange | PASS |
| Ubuntu 24.04 source exchange | PASS |

Browser evidence in the artifact includes `windows-native-w1-pass.png`, `windows-linux-required.png`, and `windows-source-export.png`. The W1 screenshot shows formal acceptance PASS and next-course unlock. The Windows UI correctly marks W5 as requiring Linux/WSL2 rather than falsely passing it.

These are reproducible CI engineering results. Ordinary-user Windows 10/11 testing, offline physical-machine validation, actual WSL2 handoff on a user machine, and human learning assessment remain separate and have not been performed.

## 3. Lean archive inventory

- Profile: `external-toolchain`; version: `0.1.0`.
- Exactly two PE executables: `CppAppLab.exe` and `bin/cppapplab.exe`.
- No DLLs, bundled Python runtime, `runtime/` directory, `toolchain/` directory, GCC/CMake/Ninja/GDB/GoogleTest distribution, fonts, or image payload.
- External requirements are documented: 64-bit Python 3.12+, MSYS2 UCRT64 with the frozen/validated GCC 16.2.0 toolchain and matching CMake/Ninja/GDB/GoogleTest.
- The package is a CI candidate, not yet a public Release.

## 4. Runtime dependency and notice review

The root launcher is compiled with `-municode -static`. The actual PE import table contains Windows KERNEL32 and Windows API-set CRT imports; it has no dynamic `libgcc`, `libstdc++`, or `libwinpthread` import.

The teaching engine imports `libgcc_s_seh-1.dll` and `libstdc++-6.dll`. Neither DLL is distributed in the lean archive; the user installs the matching external MSYS2 UCRT64 toolchain. The launcher adds the selected UCRT64 `bin` directory to its child process PATH.

Six exact, deduplicated, hash-pinned notice texts are copied byte-for-byte from the same frozen full CI candidate:
1. GPL-3.0 plus GCC Runtime Library Exception 3.1.
2. MinGW-w64 runtime notice.
3. MinGW-w64 COPYING notice.
4. MinGW-w64 CRT COPYING notice.
5. Winpthreads MIT/BSD notice.
6. The GCC Runtime Library Exception text is separately retained alongside GPL-3.0 (six package files total, with the notice inventory and hashes recorded in `provenance/linked-runtime-review.json`).

The final extracted ZIP inspection verified every notice byte count and SHA-256 against the provenance JSON. The MinGW-w64 notice text is retained in full, not filtered. The full-bundle audit's 63 package / 59 source-group / 14-notice queue is not misapplied to the lean ZIP: those compiler/tool binaries are not redistributed by the lean package.

This is a technical PE-import and notice-scope review, not legal advice or a legal opinion. The package retains all identified runtime notices and does not redistribute the external DLLs.

## 5. AI-generated course content provenance and review

The owner confirmed that `快速C++.md` was generated by AI at the owner's request and supplied as the source/reference for W1–W8. Both Library copies are byte-identical, 898,213 bytes, SHA-256:
`bc342d7bf5736006f21285b3f46b7305e157e81560cf86d58038dec4adb0986f`.

The original Library Markdown is not included in the learner ZIP. A full-text content scan found 119 URL-like occurrences (including local development endpoints and public technical-documentation links), no embedded Markdown/HTML image or video assets, and no long verbatim quotation blocks. The blockquote passages are short instructional emphasis/explanations; code and shell commands are standard teaching examples. The source text contains no author, copyright, or license declaration. Provenance and scan scope are recorded in `docs/COURSE_CONTENT_PROVENANCE.md` and `provenance/course-content-provenance.json`.

This is an engineering content/provenance review, not legal advice or a legal opinion. If a substantial third-party passage or unlicensed asset is identified later, it must be replaced/removed or separately cleared before redistributing that material.

## 6. Release boundary

The engineering package, extracted EXE teaching acceptance, content provenance record, and identified runtime notices have been verified. The candidate is now eligible for final PR review and main-branch merge under the user's productization instruction. The immutable public prerelease must be built from the merged main commit and independently checked; do not publish this PR artifact as the final Release. The prerelease is not Stable. Ordinary-user and human-learning validation remain outstanding.
