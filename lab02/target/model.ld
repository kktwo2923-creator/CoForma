/* Simulation only. No flash boot, SDK clock setup or board bootloader. */
ENTRY(Reset_Handler)
MEMORY { SRAM (rwx) : ORIGIN = 0x20000000, LENGTH = 256K }
SECTIONS {
  .vectors : { KEEP(*(.vectors)) } > SRAM
  .text : { *(.text*) *(.rodata*) } > SRAM
  .ARM.exidx : { *(.ARM.exidx*) } > SRAM
  .data : { *(.data*) } > SRAM
  .bss (NOLOAD) : { . = ALIGN(4); __zero = .; *(.bss*) *(COMMON) . = ALIGN(4); __end = .; } > SRAM
  __stack = ORIGIN(SRAM) + LENGTH(SRAM);
  ASSERT(__end < __stack - 4096, "RAM budget exceeded")
  /DISCARD/ : { *(.comment) *(.note*) }
}
/* RP2040 has 264 KiB SRAM. The test driver writes a nonzero boot generation
 * into the first word of scratch X (above the 256 KiB used by this target). */
