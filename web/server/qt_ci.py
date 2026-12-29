"""S12 ships a portable Actions workflow and adds a CLI regression to TaskBook."""

OPTIONS = {
    12: {
        "matrix": ("os: [windows-2025, ubuntu-22.04, ubuntu-24.04]", "os: [ubuntu-24.04]"),
        "configure": ("cmake -S . -B build -DCMAKE_CXX_COMPILER=g++ -DBUILD_TESTING=ON",
                      "cmake -S . -B build -DCMAKE_CXX_COMPILER=g++ -DBUILD_TESTING=OFF"),
        "test": ("ctest --test-dir build --output-on-failure --no-tests=error",
                 "ctest --test-dir build -N"),
    },
}

TIPS = {
    12: {
        "matrix": ("覆盖三个环境", "Ubuntu 24.04 构建成功能证明 Windows 也通过吗？在 os 中列出 Windows 和两版 Ubuntu。"),
        "configure": ("启用测试", "在 CMakeLists.txt 中找到 if(BUILD_TESTING)。关闭这个选项后还会登记 cli.blank 吗？"),
        "test": ("实际执行测试", "ctest -N 只列出测试。应执行测试、显示失败输出，并在找不到任何测试时返回错误。"),
    },
}

# Each command occupies one line in a YAML block scalar. Never evaluate learner input.
TEMPLATE = r"""name: Build and test
'on':
  push:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

jobs:
  verify:
    strategy:
      fail-fast: false
      matrix:
        __matrix__
    runs-on: ${{ matrix.os }}
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false

      - name: Install GCC and Qt for native Windows
        if: runner.os == 'Windows'
        uses: msys2/setup-msys2@v2
        id: ucrt
        with:
          msystem: UCRT64
          update: true
          install: mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja mingw-w64-ucrt-x86_64-qt6-base

      - name: Select the UCRT64 tools and generator
        if: runner.os == 'Windows'
        shell: pwsh
        env:
          MSYS2_LOCATION: ${{ steps.ucrt.outputs.msys2-location }}
        run: |
          $tools = Join-Path $env:MSYS2_LOCATION 'ucrt64\bin'
          $tools | Out-File -FilePath $env:GITHUB_PATH -Encoding utf8 -Append
          'CMAKE_GENERATOR=Ninja' | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append

      - name: Install GCC, Qt, SQLite driver and fonts for Ubuntu
        if: runner.os == 'Linux'
        run: |
          sudo apt-get -o Acquire::Retries=2 update
          sudo apt-get -o Acquire::Retries=3 install -y build-essential cmake fonts-noto-cjk libgl-dev libgl1-mesa-dev qt6-base-dev libqt6sql6-sqlite

      - name: Configure
        run: |
          __configure__
      - name: Build
        run: cmake --build build --parallel 2
      - name: Run tests
        env:
          QT_QPA_PLATFORM: offscreen
        run: |
          __test__
"""

CMAKE = r"""
if(BUILD_TESTING)
    add_test(NAME cli.blank COMMAND "${CMAKE_COMMAND}"
        "-DCLI=$<TARGET_FILE:todo>" -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/cli_blank.cmake")
    set_tests_properties(cli.blank PROPERTIES TIMEOUT 10)
endif()
"""

FILES = {
    "tests/cli_blank.cmake": r"""cmake_minimum_required(VERSION 3.18)

# Pass three spaces as one argument. A missing argument is a different case.
execute_process(
    COMMAND "${CLI}" "   "
    RESULT_VARIABLE code
    OUTPUT_VARIABLE out
    ERROR_VARIABLE err
    TIMEOUT 5
)
string(REPLACE "\r\n" "\n" err "${err}")
if(NOT "${code}" STREQUAL "2")
    message(FATAL_ERROR "cli.blank expected exit code 2, got ${code}")
endif()
if(NOT "${out}" STREQUAL "")
    message(FATAL_ERROR "cli.blank expected empty stdout, got [${out}]")
endif()
if(NOT "${err}" STREQUAL "Invalid title\n")
    message(FATAL_ERROR "cli.blank expected Invalid title on stderr, got [${err}]")
endif()
""",
}
