# 合构实验 02｜实时控制器也卡住时，谁关显示？

**对象：** CoForma RT × Host × Glass Lab。**阶段：** Cortex-M0+ 指令仿真和 Linux 伪终端联测。**基线：** [CoForma `f8f3df39`](https://github.com/kktwo2923-creator/CoForma/tree/f8f3df3921f6e4d1665663dba73fb9ea17b4b1fb)。不含可刷机固件。

## 主要发现

实验 01 证明了 Linux 应用失联时，仍在运行的实时任务能撤销许可。本轮反过来，停止执行实时侧 ARM 指令，保留 GPIO 电平，让仿真时钟继续走。**只用一根 GPIO 表示显示许可时，控制器停机并不会让已经拉高的引脚自动变低。** 因此这根线不能单独充当失效保护。

我们在同一段引脚轨迹上增加一个有独立计时能力的外部保护逻辑模型。它只观察许可和心跳引脚，不读取 FreeRTOS 状态，也不知道测试何时停止指令。许可拉低时立即关闭；许可拉高时开始计时，每次心跳翻转刷新期限；到期后关闭并锁定，必须先观察到许可拉低再重新拉高。窗口暂取 25 ms。这是待用电路验证的设计参数，不是产品规格。

[打开停机波形](evidence/wave.html) · [VCD 原始信号](evidence/cpu_freeze.vcd) · [完整场景记录](evidence/trace.json)

| `cpu_freeze` 事件 | 模拟时间 | 结果 |
| --- | ---: | --- |
| 最后一次心跳变化 | 139.070 ms | 保护模型重新计时 |
| 模拟 CPU 停机 | 143.500 ms | 原始许可与模型输出都为高 |
| 外部模型到期 | 164.070 ms | 原始许可仍高，保护输出变低 |
| 允许 CPU 恢复执行 | 200.500 ms | 已停止 57 ms，原始许可仍高 |
| 控制任务清除许可 | 200.503 ms 左右 | 旧会话未自动恢复；后续新请求才可打开 |

从停机到保护输出变低是 **20.570 ms**，从上次心跳到变低才是 **25 ms**。保护时刻由模型规则计算，不是从真实电路测得。此处模拟的是**停止执行指令**，不包括掉电、芯片复位、输出短路，或报错但仍持续发心跳的程序。引脚变低也不等于光学画面已经消失。

## 两端边界

```text
主机 Python 串口进程 ←→ 测试桥／Linux 伪终端 ←→ 虚拟 UART0
                                                │
模拟佩戴、接触、传感有效、点击 ──→ ARM FreeRTOS 控制任务
                                                │
                              GPIO25 原始许可 ──┼──→ 对照通道
                              GPIO22 心跳变化 ──┴──→ 外部计时模型 → 保护输出
```

- 目标侧复用了实验 01 未改动的 `../guard.c` 和 `../guard.h`。本轮不再用 FreeRTOS POSIX 端口运行控制任务，而是将内核、官方 `ARM_CM0` 端口、任务、启动代码编译成 Thumb 指令，直接载入虚拟 RP2040 的 SRAM。观察到 SVC 启动、SysTick 和 PendSV 切换。仅使用单核模型；不模拟上电时钟树、板载引导程序或闪存启动。
- GPIO2 接近、GPIO3 接触、GPIO5 传感有效且未折叠，三者都为高才算候选戴上；GPIO4 模拟主动按钮。继承戴稳 60 ms、等待就绪 700 ms、问询 100 ms、许可 400 ms；另要求待命后按钮先释放 20 ms，防止按住按钮重戴直接打开。佩戴输入缺失优先关，任务两次采样相隔超过 10 ms 则放弃旧会话。GPIO22 在允许显示期间由同一控制任务每约 10 ms 翻转，不能换成不受任务控制的自由运行 PWM。
- GPIO0/1 预留 TX/RX。虚拟 UART 用寄存器和 FIFO 接口，主机配置 115200、8N1。沿用 `GL` v1 的 16 字节小端控制消息，附两字节大端 CRC-16/CCITT-FALSE，首尾 `7e`，内部 `7d` / `7e` 前插 `7d` 并异或 `20`。CRC 只检测线路错误，不是认证。传输分块注入，未模拟逐比特线路时延、FIFO 的全部电气行为或真实 USB 串口。
- Linux 示例服务只准备固定的内存卡片。启动代号由测试台写入虚拟板的 scratch X，同一主机进程不自动绑定新启动代号。真实硬件需补足不重复的启动代号、重新配对、队列清空和实际内容有效期。不能据此宣称已实现主芯片休眠或唤醒。

## 结果与证据

[主机测试输出](evidence/host.txt) · [模型测试输出](evidence/model.txt) · [镜像核验](evidence/image.txt)

13 个模型场景全部通过，每轮 226 个测试步骤（含重启前片段）。3 次确定性回归生成相同的 JSON，归档 1 份；重复运行不是独立硬件样本。`check_trace.py` 另行根据原始引脚变化复算保护输出。分别更改许可、到期时刻、停机指令计数、心跳时间的四个反例均被检查器拒绝。

| 类别 | 场景名 |
| --- | --- |
| 正常与传感 | `normal`、`invalid_inputs`、`fault` |
| 会话与优先级 | `stale_after_wear`、`simultaneous`、`stale_boot` |
| 超时与线路 | `request_timeout`、`no_host`、`line_noise`、`wrong_pulse` |
| 控制器停顿 | `cpu_freeze`、`short_stall` |
| Linux 伪终端 | `pty_roundtrip`（实际独立进程与隔离 PTY，非物理线路） |

此外，五组主机测试覆盖帧边界、会话、长流、进程桥和终端恢复。实验 01 的原有 54 个文件全部保持不变，重新运行了 133 个断言、8 个显示场景及佩戴和音乐测试。

## 从 `CoForma/` 根目录复现

1. 只核对归档，不需要联网、编译器或模拟器：

```sh
python3 -B verify.py
sha256sum -c lab02/vendor/ARM_CM0.sha256
python3 -B lab02/test/check_trace.py
python3 -B lab02/test/wave.py lab02/evidence/trace.json build/replay02
cmp build/replay02/wave.html lab02/evidence/wave.html
cmp build/replay02/cpu_freeze.vcd lab02/evidence/cpu_freeze.vcd
```

2. 重新运行：需要 Linux、Python 3.9+（含 `termios` 和 `os.openpty`）、Node 18+、Zig 0.13.0、curl、tar、sha512sum。禁用 Python 的 `-O`，在空输出目录执行。`ZIG` 可指向 Zig 的绝对路径。测试不需要 root，不打开物理设备。

```sh
set -e
python3 -B lab02/host/test_host.py
export OUT="$PWD/build/lab02"
mkdir -p "$OUT"
sh lab02/build-model.sh
python3 -B lab02/test/image.py "$OUT/rt-model.elf"
(
  cd "$OUT"
  curl -fsSL https://registry.npmjs.org/rp2040js/-/rp2040js-1.4.4.tgz -o rp.tgz
  echo 'c0e6dfaaae1b41d9de876e8739191d8cd994b7c570a0dd8979906fe51bbbf7f7d043b5fbcbd7ee4e08258824c5fc51873eb6b9473c5f9de3dae64370987751cf  rp.tgz' | sha512sum -c -
  tar -xzf rp.tgz
)
python3 -B lab02/test/run_model.py "$OUT/rt-model.bin" "$OUT/result.json" "$OUT/package"
python3 -B lab02/test/check_trace.py "$OUT/result.json"
python3 -B lab02/test/wave.py "$OUT/result.json" "$OUT/plots"
```

应看到 `PASS 13 scenarios`，且所有场景最终许可均为 0。结果中间时刻取决于编译器和模拟器，本包的时刻只对应归档版本。原始测试宿主为 Android ARM64 Linux，Python 3.12、Node 22.23.5、Zig 0.13.0。Zig `objcopy` 在该宿主有 ABI 回退提示；独立校验确认 ELF 无动态加载段、入口与复位向量一致，4 个载入段与 4904 字节 SRAM 文件逐字节吻合。**输出不是 UF2，不要刷机。**

仿真以 125 MHz 名义时钟计时。模型进入 WFI 后，测试台推进到下一次定时事件，调用模拟器自身的中断仲裁；不直接调用模拟固件的业务函数。主机桥接等待期间虚拟时间不流逝。不要用这些时间推断真机最坏延迟、耗电、常驻功率或续航。

## 下一次上板的最小验收

先用 MCU、按键、两路逻辑观测和 LED 替代显示。保护输出应来自具有独立时基、默认关闭的外部电路，而不是另一个同 MCU 任务。同步采集原始许可、心跳、保护输出、复位、摘下输入；分别模拟主机失联、控制任务停止、断电和重启。记录超时离散性与最坏值，确认恢复时不会复现旧会话，再谈接光机。RP2040 只是实验对象，不是量产选型。

## 来源和许可范围

- `lab02/vendor/ARM_CM0/` 4 个文件取自 [FreeRTOS-Kernel V11.2.0 的 ARM_CM0 移植](https://github.com/FreeRTOS/FreeRTOS-Kernel/tree/0adc196d4bd52a2d91102b525b0aafc1e14a2386/portable/GCC/ARM_CM0)，与该提交的文件对象逐一匹配。保留原版权声明与 MIT 条款。上轮 `vendor/FreeRTOS-Kernel/` 同样保留其[许可原文](../vendor/FreeRTOS-Kernel/LICENSE.md)。
- [rp2040js 1.4.4](https://www.npmjs.com/package/rp2040js/v/1.4.4) 和 [Zig](https://ziglang.org/download/) 是外部测试工具，不打入本源码包。
- **上述 FreeRTOS 文件的 MIT 许可不覆盖 CoForma 的原创部分。CoForma 原创部分尚未指定开源许可证。** 本实验不更改项目许可，也不自行授予额外权利。
