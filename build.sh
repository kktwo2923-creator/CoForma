#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")" && pwd)
k=${KERNEL_DIR:-$root/vendor/FreeRTOS-Kernel}
p=$k/portable/ThirdParty/GCC/Posix
out=${OUT:-$root/build}
cc=${CC:-cc}
mkdir -p "$out"
"$cc" -O2 -std=gnu11 -Wall -Wextra -pthread -I"$root" -I"$k/include" -I"$p" \
  "$root/sim.c" "$root/guard.c" "$k/tasks.c" "$k/queue.c" "$k/list.c" \
  "$k/portable/MemMang/heap_4.c" "$p/port.c" "$p/utils/wait_for_event.c" \
  -o "$out/rt-side"
"$cc" -O2 -std=gnu11 -Wall -Wextra "$root/guard.c" "$root/check.c" -o "$out/check"
