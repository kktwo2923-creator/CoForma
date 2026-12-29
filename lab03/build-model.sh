#!/bin/sh
# Simulation only. No hardware bootloader or device deployment.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${OUT:-$here/build}
mkdir -p "$out"
out=$(cd "$out" && pwd)
cd "$here"
k=../vendor/FreeRTOS-Kernel
t=../lab02/target
p=../lab02/vendor/ARM_CM0
z=${ZIG:-zig}
"$z" cc -target thumb-freestanding-eabi -mcpu=cortex_m0plus -std=gnu11 \
 -Oz -ffreestanding -nostdlib -fno-stack-protector -fno-builtin -fno-unwind-tables \
 -ffunction-sections -fdata-sections -Wall -Wextra -Werror \
 -Itarget -I"$t" -I"$t/freestanding" -I"$p" -I"$k/include" -I.. \
 "$t/start.c" "$t/wire.c" target/controller.c target/power.c ../guard.c \
 "$k/tasks.c" "$k/list.c" "$p/port.c" "$p/portasm.c" \
 -g -Wl,--gc-sections -T "$t/model.ld" -Wl,-e,Reset_Handler -o "$out/power.elf"
"$z" objcopy -O binary "$out/power.elf" "$out/power.bin"
python3 -B ../lab02/test/image.py "$out/power.elf"
