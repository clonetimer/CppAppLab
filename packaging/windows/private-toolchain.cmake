# Resolve the colocated MinGW prefix at configure time, even after moving the package.
get_filename_component(CMAKE_SYSROOT "${CMAKE_CURRENT_LIST_DIR}/toolchain" ABSOLUTE)
set(CMAKE_CXX_COMPILER "${CMAKE_SYSROOT}/bin/g++.exe")
set(CMAKE_C_COMPILER "${CMAKE_SYSROOT}/bin/gcc.exe")
