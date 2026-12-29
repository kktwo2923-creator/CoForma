# 合构 CoForma

**CoForma 是面向下一代个人智能终端的操作系统与硬件协同研究项目。** “合构”指系统与硬件一起设计。我们从智能眼镜开始，以 Linux + RTOS 为主线，研究哪些能力可以随设备形态变化而保留。

## 研究分工

```text
合构 CoForma
├── CoForma OS · 操作系统
│   ├── Host · Linux 主系统
│   ├── RT · 实时系统
│   ├── Mind · AI 智能服务
│   └── Interact · 通用人机交互框架
└── CoForma Devices · 终端硬件
    ├── Glass Lab · 智能眼镜实验室
    └── Future Lab · 其他未来终端实验室
```

这些名称标识研究方向，不代表已发布的产品或 Git 分支。**CoForma OS 尚处在原型研究阶段。**

| 方向 | 负责什么 | 当前进度 |
| --- | --- | --- |
| CoForma Host | 运行应用、准备内容、管理服务 | 已验证独立的 Linux 导航示例进程 |
| CoForma RT | 处理佩戴事件、控制显示许可与超时 | 已在 FreeRTOS 官方 POSIX 端口运行控制任务，未选定量产 RTOS |
| CoForma Mind | 接入厂商或用户选择的 AI 服务，在授权范围内调用系统能力 | 规划中 |
| CoForma Interact | 把选择、确认、输入与显示等操作映射到不同终端 | 已有佩戴与媒体联动样例，通用框架仍在规划 |
| Glass Lab | 验证眼镜的传感器、显示和计算硬件如何与系统配合 | 实验 01 已完成软件仿真，尚未接入真实硬件 |
| Future Lab | 用其他终端形态检验系统和交互设计能否复用 | 预留方向，尚未选定设备 |

## Glass Lab · 实验 01

导航卡片还在眼前，但应用卡住了，谁负责把它关掉？

原型让 Linux 准备内容，由 FreeRTOS 任务判断此刻是否允许显示。摘下眼镜或应用失联时，实时侧无需等待应用同意，即可撤销显示许可。戴回眼镜后，音乐可以按条件继续，旧导航卡片则不能自行重开。

**现在是同一 Linux 宿主上的进程仿真，不是可刷入眼镜的固件。** 运行了 FreeRTOS 官方 POSIX 端口和独立应用进程。传感器、显示开关和播放器仍是模拟输入或软件状态，未测双芯片功耗、硬件时延或续航。

- [实验 01：显示许可、故障场景与协议](Lab-01.md)
- [佩戴检测：为什么摘下后不总是自动续播](Wear.md)
- [原始记录](evidence/) · 下载 [replay.html](replay.html) 后用浏览器离线逐步查看，不需要连接设备。

## 复现

Linux，支持 pthread 的 C11 编译器，Python 3.9+。已包含实验所需的上游源文件。无需 root；测试只对自身启动的子进程发送暂停、恢复或终止信号。

```sh
# 在仓库根目录，先检查归档证据
python3 -B verify.py

# 重新编译和执行
sh build.sh
python3 -B run.py
python3 -B wear_demo.py

# 只回放自己刚刚生成的数据
python3 -B replay.py build/trace.json > my-run.html
```

| 实验 | 已归档的结果 |
| --- | --- |
| 纯 C 状态机 | 每轮 133 个断言，覆盖超时边界、摘下、重戴、重复消息和计时回绕 |
| 显示许可 | 每轮 8 个场景，3 轮共 201 个事件快照 |
| 佩戴与音乐 | 4 组负输入，8 个续播场景。用户手动暂停优先于自动恢复 |

## 从这里继续

- 读 [guard.c](guard.c)：纯 C 控制逻辑，不绑定 Linux、FreeRTOS 或某款眼镜。
- 读 [sim.c](sim.c) 和 [linux_service.py](linux_service.py)：两端如何协作、超时和恢复。
- 读 [wear_demo.py](wear_demo.py)：将传感器判断、佩戴状态和播放策略分开。
- 下一步：让独立 MCU 用按键或接近传感器接收摘戴事件，以 LED 表示许可，用逻辑分析仪测量故障时是否真正关闭。

## 第三方代码

`vendor/FreeRTOS-Kernel/` 是 [FreeRTOS-Kernel V11.2.0](https://github.com/FreeRTOS/FreeRTOS-Kernel/tree/0adc196d4bd52a2d91102b525b0aafc1e14a2386) 的未修改子集，保留了上游署名与 [MIT 许可](vendor/FreeRTOS-Kernel/LICENSE.md)。该许可仅指相应上游文件。本项目原创部分尚未指定开源许可证。
