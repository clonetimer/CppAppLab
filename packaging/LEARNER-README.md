# CppAppLab learner package

This is a relocatable, prebuilt learner distribution for Ubuntu @TARGET_UBUNTU_VERSION@ LTS x86_64, including native Ubuntu and Ubuntu @TARGET_UBUNTU_VERSION@ under WSL2.

## 25 个正式任务 / 25 formal lessons

The Linux package supports **all 25 registered W1-W9 tasks**. The platform executable is prebuilt; learner C++ source is compiled and checked locally with the installed Ubuntu toolchain. The package includes the course catalog, lessons, progressive hints, learner templates, fixed acceptance fixtures and separate reference baselines.

The frozen formal course contract contains 617 checks across 25 tasks. The Windows-native W1-W4 restriction does not apply to this Linux package.

## 开始学习 / Start learning

For the browser workbench, from the extracted package directory run:

\`\`\`bash
./start-web-workbench
\`\`\`

Open the printed local URL, normally http://127.0.0.1:8765/. Keep the terminal open; Ctrl+C stops the service. The server binds to 127.0.0.1 only. If the port is occupied, use \`CPPAPPLAB_WEB_PORT=8766 ./start-web-workbench\`.

For the interactive CLI learning home:

\`\`\`bash
./cppapplab
\`\`\`

Choose **Continue learning**, or start/resume the next unlocked lesson directly:

\`\`\`bash
./cppapplab learn
./cppapplab learn w1.hello-world
\`\`\`

After editing the task's declared source files, use the printed package commands to build, run and formally check the task. A PASS records evidence and unlocks the next task. Workspaces and progress are stored outside the extracted package, so replacing or relocating the package does not erase learner data.

## System tools required for task acceptance

Install the Ubuntu packages once:

\`\`\`bash
sudo apt update
sudo apt install -y build-essential cmake git gdb libgtest-dev python3
\`\`\`

Then run:

\`\`\`bash
bash scripts/check_environment.sh
\`\`\`

The prebuilt CppAppLab engine is included. GCC, CMake and GoogleTest are still required because the 25 lessons compile learner C++ source and execute their fixed acceptance fixtures locally. GDB is used by the environment and debugging lessons. The optional C++20/23 comparison labs retain their separately documented GCC 13 profile.

## What is included

- Prebuilt native Linux x86_64 CppAppLab executable and CLI
- Local browser workbench service and static UI
- All 25 W1-W9 task lessons, catalog entries and progressive hints
- Learner workspace templates and platform-owned acceptance fixtures
- Separate reference baselines required by fixed multi-stage checks
- Environment checker, first-use guide, package identity and checksums

Reference baselines are not copied into learner workspaces by the \`learn\` command. The package is relocatable and does not include the system compiler or GoogleTest.

## Persistent data

- Learner workspaces: \`~/cppapplab-work/\`
- Progress and acceptance history: the user's CppAppLab state directory under the home directory (or \`CPPAPPLAB_STATE_DIR\` when explicitly set)

These directories are outside the extracted package.

## Package identity

See \`BUILD-INFO.txt\` for the exact source commit and Ubuntu target. Verify the archive against \`SHA256SUMS\` before extraction.
