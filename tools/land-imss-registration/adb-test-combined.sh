#!/usr/bin/env bash
# Explicitly invoked ADB test; never called by the offline patcher or ROM build.
set -euo pipefail
cd -- "$(dirname -- "$0")"
target=/vendor/lib64/libril-qc-hal-qmi.so
idl=/vendor/lib64/libqmiservices.so
combined=3e8f7d7a27805eec71cddad36f67b33bfcd50a82c5ad4572e08fe41f45386683
registration=7b823fdfa39283e8f36e4d70decd31f061785888d70aba5d8ee5705a4dd7781d
stock=18140e4640fe30b283dca61eabcf4ace42dbf6907a461cbbe2e92fc0b601293d
[[ $# == 1 && ( $1 == apply || $1 == rollback ) ]] || {
    echo 'Usage: bash adb-test-combined.sh apply|rollback' >&2; exit 2;
}
[[ "$(adb shell id -u | tr -d '\r')" == 0 ]] || {
    echo 'Use already authorized root ADB; this script does not call adb root.' >&2; exit 2;
}
args=$1
src=-
if [[ $args == apply ]]; then
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    adb exec-out "nsenter -t 1 -m -- cat $target" > "$work/ril.so"
    adb exec-out "nsenter -t 1 -m -- cat $idl" > "$work/idl.so"
    python3 patch-imss-combined.py "$work/ril.so" "$work/idl.so" "$work/combined.so"
    src="/data/local/tmp/land-imss-combined-$(basename "$work").so"
    adb push "$work/combined.so" "$src" >/dev/null
fi

if ! adb shell -T "nsenter -t 1 -m -- sh -s $args $src $combined $registration $stock" <<'ANDROID'
set -eu
action=$1 src=$2 combined=$3 registration=$4 stock=$5
dst=/vendor/lib64/libril-qc-hal-qmi.so
hash() { sha256sum "$1" | awk 'NR==1 {print $1}'; }
primary_pid() { getprop init.svc_debug_pid.vendor.qcrild; }
test "$(id -u)" = 0
test "$(getprop ro.product.device)" = land
test "$(getenforce)" = Enforcing
case "$(uname -r)" in 4.19.*) ;; *) exit 1 ;; esac
before=$(primary_pid)
case "$before" in ''|*[!0-9]*) echo "No verified primary QCRIL PID"; exit 1;; esac
test "$before" -gt 1
test "$(readlink "/proc/$before/ns/mnt")" = "$(readlink /proc/1/ns/mnt)"
oldhash=$(hash "$dst")
if test "$action" = rollback; then
    test "$oldhash" = "$combined"
    # Stop before popping the mount so no restarted process can see the wrong file.
    setprop ctl.stop vendor.qcrild
    i=0
    while test "$(getprop init.svc.vendor.qcrild)" != stopped; do
        i=$((i+1)); test "$i" -lt 15 || { setprop ctl.start vendor.qcrild; exit 1; }
        sleep 1
    done
    trap 'setprop ctl.start vendor.qcrild' EXIT
    umount "$dst"
    case "$(hash "$dst")" in "$registration"|"$stock") ;; *) exit 1 ;; esac
    echo "$(hash "$dst") restored; starting primary QCRIL"
    exit 0
fi
test "$(getprop gsm.sim.state)" = LOADED,ABSENT
case "$oldhash" in "$registration"|"$stock") ;; *) echo "Unexpected mounted RIL SHA-256"; exit 1 ;; esac
test "$(hash "$src")" = "$combined"
context=$(ls -Z "$dst" | awk 'NR==1 {print $1}')
case "$context" in u:object_r:*:s0) ;; *) echo "Invalid original SELinux context"; exit 1 ;; esac
chmod 0644 "$src"
chown 0:0 "$src"
chcon "$context" "$src"
mount --bind "$src" "$dst"
undo() {
    # Pop this test layer only. Do not unmount the prior registration-only layer.
    umount "$dst" && setprop ctl.restart vendor.qcrild ||
      echo 'Automatic recovery did not complete; a normal reboot clears the temporary bind mount.' >&2
}
trap undo EXIT
test "$(hash "$dst")" = "$combined"
echo "COMBINED PATCH MOUNTED; restarting only primary QCRIL"
setprop ctl.restart vendor.qcrild
i=0
ino=$(stat -c '%i' "$dst")
while test "$i" -lt 20; do
    pid=$(primary_pid)
    case "$pid" in
      ''|*[!0-9]*) ;;
      *) if test "$pid" -gt 1 && test "$pid" != "$before" &&
            awk -v ino="$ino" '$5==ino && $2~/x/ && $6 ~ /(\/libril-qc-hal-qmi\.so$|\/land-imss-combined-)/ {ok=1} END{exit !ok}' "/proc/$pid/maps" 2>/dev/null; then
            test "$(hash "$dst")" = "$combined"
            trap - EXIT
            echo "COMBINED PATCH LOADED OK: primary PID $pid"
            rm -f "$src"
            exit 0
         fi ;;
    esac
    i=$((i+1)); sleep 1
done
echo 'Combined executable mapping was not verified; rolling back.' >&2
exit 1
ANDROID
then
    if [[ $src != - ]]; then adb shell "rm -f '$src'" >/dev/null 2>&1 || true; fi
    exit 1
fi
