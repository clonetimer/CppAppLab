# Release packaging

## Package types

P7 produces two archives from one exact Git commit: a source archive and a relocatable prebuilt learner archive. The learner archive is built separately on Ubuntu 22.04 LTS and Ubuntu 24.04 LTS x86_64.

Each learner package contains:
- Prebuilt native Linux `cppapplab` executable and CLI wrapper.
- All 25 W1-W9 course tasks, lesson cards and progressive hints.
- Learner templates, fixed acceptance fixtures and separate reference baselines.
- Local browser workbench service and UI.
- Environment checker, first-use documentation, build identity and checksums.

The package does not bundle GCC, CMake, GoogleTest or the Ubuntu operating system. Learner source is compiled and formally checked using the target machine's Ubuntu toolchain.

## Supported targets

- Native Ubuntu 22.04 LTS x86_64.
- Native Ubuntu 24.04 LTS x86_64.
- Ubuntu 22.04/24.04 under WSL2 on Windows.
- GCC/C++17, CMake and GoogleTest for the 25 formal learner acceptance contracts.
- GDB for environment and debugging lessons.

The Linux engine accepts all 25 registered tasks. The native Windows engine remains W1-W4 only in the current RC and its 25-task expansion is deferred.

## Build and test

```bash
sudo apt update
sudo apt install -y build-essential cmake git gdb libgtest-dev python3
cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCPPAPPLAB_FETCH_GTEST=OFF
cmake --build build-release --parallel 2
bash scripts/package_release.sh build-release/cppapplab dist
(cd dist && sha256sum --check SHA256SUMS)
archive="$(find dist -name 'CppAppLab-learner-*.tar.gz' -print -quit)"
bash scripts/smoke_learner_package.sh "$archive"
python3 tests/test_linux_25_task_package.py "$archive" --output dist/linux-25-evidence
```

## 25-task package acceptance

The Linux release workflow extracts and relocates the actual learner archive, then runs each formal task in prerequisite order. It requires:
1. The untouched learner starter to produce a valid formal PASS or FAIL with the exact contract count; some lessons intentionally provide a complete runnable example.
2. The package's separate reference solution to pass the same fixed check.
3. The exact contract count in `course/tasks.tsv` to pass.
4. All 25 tasks and 617 fixed checks to pass on both Ubuntu versions.
5. The existing relocated browser workbench smoke test to pass.

This is stronger than merely checking that the catalog lists 25 tasks. Per-task logs and JSON evidence are retained as CI artifacts.

## CI artifacts

The Linux package workflow uploads:
- Source and learner tarballs for the matching Ubuntu version.
- Package manifest and SHA256SUMS.
- Per-task starter/reference acceptance JSON and logs.

These are CI candidates until a versioned GitHub prerelease is created. Windows Native 25/25 is not a prerequisite for the Linux release.
