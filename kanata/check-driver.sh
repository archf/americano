#!/usr/bin/env bash
set -euo pipefail

# Argument is the VirtualHIDDevice *package* version from Kanata's release notes,
# not the Karabiner-Elements app version or the internal DriverKit version.
required=${1:?Pass the required Karabiner-DriverKit-VirtualHIDDevice version}
required=${required#v}
manager=/Applications/.Karabiner-VirtualHIDDevice-Manager.app/Contents
daemon='/Library/Application Support/org.pqrs/Karabiner-DriverKit-VirtualHIDDevice/Applications/Karabiner-VirtualHIDDevice-Daemon.app/Contents'
identifier=org.pqrs.Karabiner-DriverKit-VirtualHIDDevice

for plist in "$manager/Info.plist" "$daemon/Info.plist"; do
  if ! installed=$(plutil -extract CFBundleShortVersionString raw -o - "$plist" 2>/dev/null); then
    printf 'Cannot read VirtualHIDDevice version from %s; install/activate v%s.\n' "$plist" "$required" >&2
    exit 1
  fi
  if [[ $installed != "$required" ]]; then
    printf 'VirtualHIDDevice v%s found; Kanata requires v%s (%s).\n' "$installed" "$required" "$plist" >&2
    printf 'Review Karabiner-Elements compatibility before changing the driver. No driver was changed.\n' >&2
    exit 1
  fi
done

# Package 6.2.0 contains DriverKit 1.8.0. Compare active extension with the
# installed bundle, rather than confusing the two independent version numbers.
extension="$manager/Library/SystemExtensions/$identifier.dext/Contents/Info.plist"
driver=$(plutil -extract CFBundleShortVersionString raw -o - "$extension")
extensions=$(systemextensionsctl list)
if ! awk -v id="$identifier" -v version="$driver" '
  /\[activated enabled\]/ {
    for (i = 1; i < NF; i++)
      if ($i == id && index($(i + 1), "(" version "/") == 1) found = 1
  }
  END { exit !found }
' <<< "$extensions"; then
  printf 'VirtualHIDDevice package v%s is installed, but DriverKit %s is not active/enabled.\n' "$required" "$driver" >&2
  printf 'Activate/approve its system extension; a reboot may be needed.\n' >&2
  exit 1
fi
printf 'VirtualHIDDevice package v%s / active DriverKit %s match.\n' "$required" "$driver"
