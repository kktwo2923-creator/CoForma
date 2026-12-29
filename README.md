# Glass Lab

面向智能眼镜及其他个人智能终端的 **Linux + RTOS** 实验。我们关心的第一个问题是：导航卡片还在眼前，但应用卡住了，谁负责把它关掉？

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
