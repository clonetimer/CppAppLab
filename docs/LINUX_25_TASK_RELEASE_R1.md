# CppAppLab Linux 25/25 learner package — R1

## Decision

Prioritize the native Linux learner package for the first complete 25-task executable delivery. The existing C++17 engine already allows all registered tasks on Linux; the native Windows guard remains limited to W1-W4 and is deliberately deferred to the later Windows Native 25/25 R1 plan.

## Existing delivery foundation

`scripts/package_release.sh` already builds a relocatable, prebuilt learner archive for each supported Ubuntu LTS target:
- Ubuntu 22.04 LTS x86_64
- Ubuntu 24.04 LTS x86_64

Each package contains the native `cppapplab` executable, all 25 task lessons and hints, learner templates, fixed acceptance fixtures, reference baselines, the local browser workbench, and launch scripts. Learner workspaces and progress remain outside the extracted package.

The published `v0.1.0-rc.1` Windows release is not overwritten. Linux packages will be published as a separate next prerelease after package-level 25/25 acceptance.

## Formal package acceptance

The new `tests/test_linux_25_task_package.py` tests the extracted and relocated learner archive, not the source checkout. For each task, in prerequisite order:
1. Start the task through the packaged executable and create a real learner workspace.
2. Run the untouched learner starter and record its genuine formal PASS or FAIL. Some lessons intentionally ship a complete runnable example, so an initial PASS is valid; the harness must not manufacture a failure.
3. Copy only the declared source files from the package's separate reference baseline.
4. Run the package's fixed formal check and require the exact frozen task contract to pass.
5. Record task ID, initial result, reference result, test count, source commit, package SHA-256, and logs.

The acceptance gate is **25/25 reference PASS and 617/617 fixed formal contracts** on both Ubuntu versions. Initial starter outcomes are reported, not artificially forced to FAIL. Existing relocated browser-workbench smoke tests remain mandatory. The Windows-specific W1-W4 gate is not used as a substitute.

## Build locally

On a native Ubuntu 22.04 or 24.04 x86_64 host:
\`\`\`bash
sudo apt update
sudo apt install -y build-essential cmake git gdb libgtest-dev python3
cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCPPAPPLAB_FETCH_GTEST=OFF
cmake --build build-release --parallel 2
bash scripts/package_release.sh build-release/cppapplab dist
(cd dist && sha256sum --check SHA256SUMS)
archive="$(find dist -name 'CppAppLab-learner-*.tar.gz' -print -quit)"
bash scripts/smoke_learner_package.sh "$archive"
python3 tests/test_linux_25_task_package.py "$archive" --output dist/linux-25-evidence
\`\`\`

## User installation

Extract the archive and run \`./cppapplab\` for the interactive terminal learning home, or \`./start-web-workbench\` for the local browser workbench. The prebuilt CppAppLab engine is included; GCC, CMake and GoogleTest are required to compile learner exercises and execute the fixed course acceptance fixtures. Ubuntu 22.04 and 24.04 archives are separate and must not be interchanged.

## Release gate

Do not publish a Linux prerelease until both Ubuntu matrix jobs pass the extracted 25-task test and browser smoke test, and the two final archive SHA-256 values plus package manifests are independently verified. Windows Native 25/25 is not a prerequisite.
