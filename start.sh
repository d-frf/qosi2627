
#!/usr/bin/env bash

# System dependency checker and setup launcher

set -uo pipefail

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()    { echo -e "${GREEN}[OK]${NC} $*"; }
warning() { echo -e "${YELLOW}[WARNING]${NC} $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*"; }

# --------------------------------
# ROOT PRIVILEGES
# --------------------------------

run_as_root() {
    if [[ $EUID -eq 0 ]]; then
        "$@"
    elif command -v sudo >/dev/null 2>&1; then
        sudo "$@"
    else
        error "Root privileges required. Install sudo or run as root."
        return 1
    fi
}

# --------------------------------
# PACKAGE MANAGER
# --------------------------------

detect_package_manager() {
    for manager in apt-get dnf yum pacman zypper apk emerge xbps-install; do
        if command -v "$manager" >/dev/null 2>&1; then
            echo "$manager"
            return 0
        fi
    done

    error "No supported package manager found!"
    return 1
}

install_package() {
    local package="$1"
    local manager="$2"

    echo "[INFO] Installing package: $package"

    case "$manager" in
        apt-get)
            run_as_root apt-get update &&
            run_as_root apt-get install -y "$package"
            ;;
        dnf)
            run_as_root dnf install -y "$package"
            ;;
        yum)
            run_as_root yum install -y "$package"
            ;;
        pacman)
            run_as_root pacman -S --needed --noconfirm "$package"
            ;;
        zypper)
            run_as_root zypper --non-interactive install "$package"
            ;;
        apk)
            run_as_root apk add "$package"
            ;;
        emerge)
            run_as_root emerge --ask=n "$package"
            ;;
        xbps-install)
            run_as_root xbps-install -y "$package"
            ;;
        *)
            error "Unsupported package manager: $manager"
            return 1
            ;;
    esac
}

# --------------------------------
# ENSURE COMMAND EXISTS
# --------------------------------

ensure_command() {
    local binary="$1"
    shift

    if command -v "$binary" >/dev/null 2>&1; then
        info "$binary is already installed"
        return 0
    fi

    warning "$binary is missing"

    local manager
    manager=$(detect_package_manager) || return 1

    local package=""

    case "$manager" in
        apt-get)     package="$1" ;;
        dnf)         package="$2" ;;
        yum)         package="$3" ;;
        pacman)      package="$4" ;;
        zypper)      package="$5" ;;
        apk)         package="$6" ;;
        emerge)      package="$7" ;;
        xbps-install) package="$8" ;;
    esac

    if [[ -z "$package" ]]; then
        error "No package mapping for $binary on $manager"
        return 1
    fi

    install_package "$package" "$manager" || return 1

    if command -v "$binary" >/dev/null 2>&1; then
        info "$binary successfully installed"
    else
        error "$binary was not found after installation"
        return 1
    fi
}

# --------------------------------
# DOCKER
# --------------------------------

echo "================================"
echo "       CHECKING DOCKER"
echo "================================"

ensure_command docker \
    docker.io \
    docker \
    docker \
    docker \
    docker \
    docker \
    app-containers/docker \
    docker || exit 1

docker --version

if docker info >/dev/null 2>&1; then
    info "Docker daemon is running"
else
    warning "Docker daemon is not running or accessible"
fi

# --------------------------------
# DOCKER COMPOSE
# --------------------------------

echo
echo "================================"
echo "     CHECKING DOCKER COMPOSE"
echo "================================"

if docker compose version >/dev/null 2>&1; then
    info "Docker Compose plugin is installed"
    docker compose version

elif command -v docker-compose >/dev/null 2>&1; then
    info "Standalone Docker Compose is installed"
    docker-compose --version

else
    warning "Docker Compose is missing"

    manager=$(detect_package_manager) || exit 1

    case "$manager" in
        apt-get)      package="docker-compose-v2" ;;
        dnf)          package="docker-compose-plugin" ;;
        yum)          package="docker-compose-plugin" ;;
        pacman)       package="docker-compose" ;;
        zypper)       package="docker-compose" ;;
        apk)          package="docker-cli-compose" ;;
        emerge)       package="app-containers/docker-compose" ;;
        xbps-install) package="docker-compose" ;;
    esac

    install_package "$package" "$manager" || exit 1

    if docker compose version >/dev/null 2>&1; then
        info "Docker Compose successfully installed"
    elif command -v docker-compose >/dev/null 2>&1; then
        info "Standalone Docker Compose successfully installed"
    else
        error "Docker Compose installation could not be verified"
        exit 1
    fi
fi

# --------------------------------
# X11
# --------------------------------

echo
echo "================================"
echo "          CHECKING X11"
echo "================================"

ensure_command xdpyinfo \
    x11-utils \
    xorg-x11-utils \
    xorg-x11-utils \
    xorg-xdpyinfo \
    xdpyinfo \
    xdpyinfo \
    x11-apps/xdpyinfo \
    xorg-xdpyinfo || warning "Could not install X11 utilities"

# --------------------------------
# DISPLAY ENVIRONMENT
# --------------------------------

echo
echo "================================"
echo "        DISPLAY CHECK
================================"

if [[ -n "${DISPLAY:-}" ]]; then
    info "DISPLAY is set to: $DISPLAY"

    if xdpyinfo >/dev/null 2>&1; then
        info "X11 server is accessible"
    else
        warning "Cannot connect to X11 server"
    fi
else
    warning "DISPLAY environment variable is not set"
fi

if [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
    info "Wayland detected: $WAYLAND_DISPLAY"
fi

# --------------------------------
# SETUP CORE
# --------------------------------

echo
echo "================================"
echo "           SETUP CORE"
echo "================================"

if [[ $# -gt 1 ]]; then
    error "Usage: $0 [core_directory]"
    exit 1
fi

core_dir="${1:-.}"

if [[ ! -d "$core_dir" ]]; then
    error "Directory does not exist: $core_dir"
    exit 1
fi

cd "$core_dir" || {
    error "Could not enter directory: $core_dir"
    exit 1
}

info "Working directory: $(pwd)"

if [[ ! -f "docker-compose.yml" || ! -f "setup.sh" ]]; then
    error "docker-compose.yml or setup.sh is missing in $core_dir"
    exit 1
fi

echo "[INFO] Executing setup.sh..."

bash ./setup.sh || {
    error "setup.sh failed"
    exit 1
}

if [[ ! -x "./core-gui" ]]; then
    error "core-gui does not exist or is not executable"
    exit 1
fi

echo "[INFO] Launching core-gui..."

./core-gui

./core-gui -d