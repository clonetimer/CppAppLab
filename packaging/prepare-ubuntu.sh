#!/usr/bin/env bash
# Installed as ./prepare-ubuntu. The package builder substitutes the build series.
set -Eeuo pipefail

mode="${1:---check}"
case "$mode" in
    --check|--install|--startup|--platform) ;;
    *) echo "Usage: ./prepare-ubuntu [--check|--install]" >&2; exit 2 ;;
esac
if (( $# > 1 )); then
    echo "Usage: ./prepare-ubuntu [--check|--install]" >&2
    exit 2
fi

target='@TARGET_UBUNTU_VERSION@'
ID= VERSION_ID=
if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    source /etc/os-release
fi
if [[ "$(uname -m)" != x86_64 ]]; then
    echo "[FAIL] 本包需要 x86_64 处理器，请使用对应架构的程序包。" >&2
    exit 2
fi
if [[ "$ID:$VERSION_ID:$target" == ubuntu:22.04:24.04 ]]; then
    echo "[FAIL] 本包基于 Ubuntu 24.04 构建。请为 Ubuntu 22.04 选择基于 22.04 构建的通用包，无需替换系统 glibc。" >&2
    exit 2
fi
# The CLI does not need the development stack, even on first launch.
if [[ "$mode" == --platform ]]; then exit 0; fi
if [[ "$ID" != ubuntu || ! "$VERSION_ID" =~ ^(22|24)\.04$ ]]; then
    echo "[提示] 自动配置只支持 Ubuntu 22.04 / 24.04 x86_64，未修改系统。" >&2
    if [[ "$mode" == --startup ]]; then exit 0; fi
    exit 2
fi

packages=(python3 build-essential cmake git gdb libgtest-dev
          qt6-base-dev libqt6sql6-sqlite libgl-dev libgl1-mesa-dev fonts-noto-cjk)
missing=()
scan_packages() {
    local item
    missing=()
    for item in "${packages[@]}"; do
        if [[ "$(dpkg-query -W -f='${db:Status-Status}' "$item" 2>/dev/null)" != installed ]]; then
            missing+=("$item")
        fi
    done
}

install_missing() {
    local -a command=(/usr/bin/apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=25 -o Acquire::https::Timeout=25)
    if (( EUID != 0 )); then
        if [[ ! -x /usr/bin/sudo ]]; then
            echo "[FAIL] 需要管理员安装上述软件包，当前系统未提供 sudo。" >&2
            return 1
        fi
        command=(/usr/bin/sudo "${command[@]}")
    fi
    "${command[@]}" update || return 1
    "${command[@]}" --no-remove install -y "${missing[@]}" || return 1
    scan_packages
    if (( ${#missing[@]} )); then
        echo "[FAIL] 安装后仍缺少 ${missing[*]}" >&2
        return 1
    fi
}

scan_packages
if (( ${#missing[@]} )); then
    echo "[提示] W1–W9、S1–S14 完整开发环境缺少 ${missing[*]}" >&2
    if [[ "$mode" == --startup && -t 0 && -t 2 ]]; then
        printf '是否通过 Ubuntu 软件源安装缺项？可能需要 sudo 密码。输入 y 安装，回车跳过 [y/N] ' >&2
        if read -r consent && [[ "$consent" =~ ^([yY]|[yY][eE][sS])$ ]]; then
            mode=--install
        fi
    fi
    if [[ "$mode" != --install ]]; then
        echo "请在解压目录运行 ./prepare-ubuntu --install 完成配置。未配置时，部分课程无法编译。" >&2
        if [[ "$mode" == --startup ]]; then exit 0; fi
        exit 1
    fi
    if ! install_missing; then
        echo "[FAIL] 请检查网络、Ubuntu 软件源及权限，再运行 ./prepare-ubuntu --install。" >&2
        exit 1
    fi
fi
for tool in python3 g++ make cmake ctest git gdb ldd; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "[FAIL] 找不到 $tool，请检查 PATH 和 Ubuntu 软件包。" >&2
        if [[ "$mode" == --startup ]]; then exit 0; fi
        exit 1
    fi
done
echo "[PASS] Ubuntu $VERSION_ID x86_64，W1–W9、S1–S14 开发工具和依赖已就绪。"
