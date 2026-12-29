#!/usr/bin/env bash
# Provision the red attacker box with a baseline toolkit. Run once after the
# container is up:  docker exec purple-arena-red-1 bash /provision.sh
#
# Kept deliberately lean so it installs fast on modest hardware. Add more tools
# by editing PKGS. Everything here operates only against arena_net targets; the
# container has no route off that internal network.
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

PKGS=(
  nmap            # recon / port + service scan
  curl            # http probing
  netcat-openbsd  # raw tcp
  sqlmap          # sql injection
  hydra           # credential brute force
  ffuf            # content / parameter fuzzing
  whatweb         # tech fingerprinting
  jq              # json wrangling
  python3         # ad-hoc payloads
  openssh-client  # ssh target interaction
)

echo "[*] updating apt index..."
apt-get update -q

echo "[*] installing: ${PKGS[*]}"
apt-get install -y --no-install-recommends "${PKGS[@]}"

echo "[+] red box provisioned. tools ready:"
for t in nmap curl nc sqlmap hydra ffuf whatweb; do
  command -v "$t" >/dev/null && echo "    - $t" || echo "    ! $t MISSING"
done
