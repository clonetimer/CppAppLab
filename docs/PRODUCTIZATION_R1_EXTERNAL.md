# R1 external-toolchain release track

Owner approved dual delivery: prioritize a lean native EXE package, retain the full portable candidate without public redistribution until its review is complete.

Baseline de704809385d4984debf4cc28332f95f28e951ce: all three main workflows passed. MIT covers project-owned code only.

Lean package must contain the native launcher, engine, existing course and web assets, MIT notice and applicable linked-runtime notices. Do not include the MSYS2 toolchain or Python distribution. Require installed Python and UCRT64 tools; use explicit CPPAPPLAB_PYTHON and CPPAPPLAB_UCRT64_ROOT, validate real compile/link/run and dependency versions. Preserve full candidate behavior and existing learning contracts.

Pending: external CLI wrapper, package builder and exact allowlist, linked runtime and embedded third-party asset license review (static GCC runtime is not automatically exempt), dependency diagnostics including GoogleTest, actual relocated EXE browser and course regression, full candidate regression, immutable release pipeline and asset checks. No public release before these gates. This initial implementation is not a tested lean package.

## Implementation increment

The external profile requires explicit absolute Python and UCRT64 paths, Python >=3.12 and GCC 16.2.0, isolates Python startup with -I, checks GTest, uses the same sysroot and engine, and labels external compiler evidence separately from bundled evidence. Other installed versions are not claimed compatible. The lean archive and extracted acceptance must pass independently; linked runtime review remains pending.



## Current lean acceptance and publication gate

The actual external-toolchain ZIP and extracted root EXE teaching acceptance passed on 2026-12-06. See [LEAN_REVIEW_R1.md](LEAN_REVIEW_R1.md) for the artifact-bound inventory, PE imports, source-material rights finding, runtime notice requirements and exact remaining publication gates. PR #106 remains draft; main is unchanged. Do not merge or publish until the source-material rights and linked-runtime notices are resolved and the final candidate is rebuilt.


## Owner source confirmation and runtime notice completion

On 2026-12-06 the owner confirmed the W1-W8 source `快速C++.md` was AI-generated at the owner's request. The source file and its byte-identical duplicate have the same SHA-256 and are not included in the lean package. Exact provenance is recorded in `docs/COURSE_CONTENT_PROVENANCE.md`.

The lean packager now includes hash-pinned GCC Runtime Library Exception/GPL, MinGW-w64 runtime/CRT/header, and winpthreads notice texts copied from the exact frozen full candidate. The teaching engine's dynamic `libgcc_s_seh-1.dll` and `libstdc++-6.dll` remain external user-installed UCRT64 dependencies; the root launcher statically links its GCC runtime. Notice inclusion does not replace final human review of the precise link scope or the AI-generated lesson content.
