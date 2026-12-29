#!/bin/sh
# Simulation ELF and raw SRAM image. Never flash these as a Pico application.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${OUT:-$here/build}
mkdir -p "$out"
out=$(cd "$out" && pwd)
cd "$here"
k=../vendor/FreeRTOS-Kernel
p=vendor/ARM_CM0
z=${ZIG:-zig}
"$z" cc -target thumb-freestanding-eabi -mcpu=cortex_m0plus -std=gnu11 \
  -Oz -ffreestanding -nostdlib -fno-stack-protector -fno-builtin -fno-unwind-tables \
  -ffunction-sections -fdata-sections -Wall -Wextra \
  -Itarget -Itarget/freestanding -I"$p" -I"$k/include" -I.. \
  target/start.c target/device.c target/wire.c ../guard.c \
  "$k/tasks.c" "$k/list.c" "$p/port.c" "$p/portasm.c" \
  -g -Wl,--gc-sections -T target/model.ld -Wl,-e,Reset_Handler -o "$out/rt-model.elf"
"$z" objcopy -O binary "$out/rt-model.elf" "$out/rt-model.bin"
