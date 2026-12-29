# 合构实验 04｜在 Android 上试戴眼镜，谁来撤销性能请求？

**直接试用：** 下载 [preview.html](preview.html) 并用支持 JavaScript 的现代浏览器打开。文件包含模拟器、实验 03 的 ARM 指令、矢量街景、界面和第三方声明，无需安装 APK、账户、蓝牙或在线服务。GitHub 源码页本身不运行 HTML。不要把内嵌的 SRAM 实验镜像刷进设备。

## 两分钟体验

1. 初始画面是模拟的步行导航。轻点视野切换到抬头看板，再点返回；左右滑动或用按键翻页。点击「沉浸」后横放手机，查看更大的画面。沉浸是网页内铺满可视区域，不依赖系统全屏权限。
2. 切换到「字幕」「提词」「识别」。提词可以编辑，其余内容是固定样例，**不是真实路线、实时翻译或视觉识别**。右转提示不可用于实际出行。
3. 「显示与交互设置」里可以切换画布、调亮度、显示纯黑背景或选用本地照片。可手动申请后置摄像头作实时背景。页面不会请求麦克风或定位，不上传或保存画面。在摘下、切后台或点击关闭时停止相机。WebView 可能不转交授权、文件选择或安全上下文，失败时仍可用默认街景。
4. 选择「识别」，展开「异常测试与任务分配」，点击「控制器停机」。观察原始请求保持高电平，但性能授权被撤销、眼前信息消失。恢复后需要主动重新打开，旧会话不能自行复活。点击「模拟过热」可看降档；「轻反馈」只触发实时侧信号，不驱动手机振动。

## 参考 Mentra，而非移植其客户端

核对了 MentraOS `dev` 的 [Android 模拟驱动](https://github.com/Mentra-Community/MentraOS/blob/892ac3c45e36407e33641a15211e0fd7e0993166/mobile/modules/bluetooth-sdk/android/src/main/java/com/mentra/bluetoothsdk/sgcs/Simulated.kt)、[首次使用流程](https://github.com/Mentra-Community/MentraOS/blob/892ac3c45e36407e33641a15211e0fd7e0993166/mobile/src/app/onboarding/welcome.tsx)、[全屏镜像](https://github.com/Mentra-Community/MentraOS/blob/892ac3c45e36407e33641a15211e0fd7e0993166/mobile/src/app/mirror/fullscreen.tsx)、[看板切换](https://github.com/Mentra-Community/MentraOS/blob/892ac3c45e36407e33641a15211e0fd7e0993166/mobile/src/components/mirror/SimulatedGlassesControls.tsx)和[布局文档](https://docs.mentraglass.com/app-devs/core-concepts/display/layouts)。首次引导的无眼镜选项受部署配置控制，不能保证每个商店版本都能看到。对应的[完整浏览器模拟器说明](https://github.com/Mentra-Community/MentraOS/blob/892ac3c45e36407e33641a15211e0fd7e0993166/agents/miniapp-browser-testing-simulator-spec.md)标为 Stub，不作为已发布产品的证据。

本版独立实现手机显示镜像与事件注入，不包含 Mentra 源码、素材或 SDK，不运行其 miniapp。默认 500 × 220，另有 576 × 288、640 × 480、640 × 200，都是画布布局试验，不能据此推断某款设备支持相同定位、位图、视场角或实际光学成像。

## 执行了哪些代码

- **试戴页：** 内嵌 [实验 03](../lab03/Lab-03.md) 同一份 5772 字节 SRAM 内容，指纹 `cd989e50cab423d5f148b9c2b251d8bdd5ca90093f75aca2b14caa8701521dde`。rp2040js 执行 Cortex-M0+ 指令、FreeRTOS、虚拟 UART 和 GPIO。主机应答、外部显示保护、性能许可和 HUD 是浏览器模型。虚拟时间只随操作和「推进 100 ms」前进；不是后台实时运行的 MCU 或完整 Linux 虚拟机。
- **Android 验收：** 本机 Android 内置浏览器实际加载单文件，检查了 412 × 915 竖屏与 880 × 412 横屏预览，四种场景 × 四种画布、翻页、看板、摘戴、重开、热限制、停机和失联。合成图片用于检查背景加载和清理；模拟拒权和合成媒体流用于检查相机异常与关闭路径，没有采集真实相机画面。未安装或登录官方 Mentra App。
- **Host：** `host/lease.py` 对经主机批准的性能会话独立限时。心跳需同代、序号递增；25 ms 未续期撤销；连续心跳也不能超过本次授权起算 1 秒。原始高电平不是续期。实验 03 的 17 组输入重新核对，共 15 段性能请求。停机例中，最后一次心跳在 142.075872 ms，授权在 167.075872 ms 到期，原始请求到 207.003472 ms 才拉低，相差 39.927600 ms。这是同一虚拟时基的回放，不是实测降频速度。
- **独立进程验证：** 只暂停测试创建的心跳发送进程。Linux 另一个进程以 `CLOCK_BOOTTIME` 计时，连接未关闭、也没有新消息，5/5 轮从最后有效心跳至观测撤销为 25.090–25.147 ms。只测软件授权，不控制 CPU、GPU、NPU 或电源。采样不构成硬实时保证；若主机裁决者自己也停住，仍需更低层独立保护。实验没有改变主机唤醒引脚的物理电平。

## 调度：不要把紧急程度当作唯一依据

`scheduler.py` 只做任务准入和目标选择。反馈留在 RT，导航走 CPU，图形和识别有许可时可选 GPU/NPU，否则在期限允许时降级到 CPU。问答只有非敏感、联网、授权、温度与电量允许并且来得及才可选云端，测试**不会真的上传或推理**。页面使用构建时生成的 40 ms 示例路由表。主机回放单独用动态授权做判定：停机前识别可选 NPU，授权撤销后 40 ms 预算可选 CPU，12 ms 则拒绝。路由只决定可否接单，不代表获得显示权；仍要在执行前复查授权，并在失效时停止对应作业。当前不含 OS 驱动或在途硬件任务抢占。

39 个路由用例中 10 个接受（含 4 个降级）、29 个拒绝。另做两组同输入、同时到达、单队列、非抢占的合成对照，跳过不可完成项。先到先服务（FIFO）与最早截止优先（EDF）的按时完成数分别是 1 对 3 和 2 对 1。因而 EDF 并不总让更多任务按时完成。费用表均为示例毫秒值，不是厂商芯片或云端实测。

## 复现与核验

保留仓库结构，在根目录用 Linux、Python 3.10+（不带 `-O`）与 Node 18+ 跑测试：

```sh
set -e
mkdir -p build/lab04
python3 -B lab04/test/check_bridge.py >build/lab04/grants.json
python3 -B lab04/test/test_scheduler.py >build/lab04/routing.json
python3 -B lab04/test/check_preview.py >build/lab04/device.json
for test in grants routing device; do cmp "build/lab04/$test.json" "lab04/evidence/$test.json"; done
python3 -B lab04/host/test_lease.py
```

最后一项为 5 轮真实进程的时间记录，数值应有变化。其余三项为可复现的确定性比较。[授权回放](evidence/grants.json) · [进程实测](evidence/clock.json) · [调度正反例](evidence/routing.json) · [独立预览核心测试](evidence/device.json)。`check_preview.py` 运行仓库内的受信任模拟代码，不要替换为任意来源的 HTML。它对照浏览器实现与 Python 版在停机、长时间连续续期两个场景中的到期时刻，不是完整浏览器测试。

若要重建 `preview.html`，先按实验 03 的复现说明得到 `build/lab03/power.bin` 和已校验的 `build/lab03/package/`。构建器要求 ARM 输入与实验 03 记录的 SHA-256 相同，并固定模拟器版本与源码树。没有新装工具的需求时直接打开随包预览即可。

```sh
python3 -B lab04/view/build.py build/lab03/power.bin build/lab03/package build/lab04/preview.html
cmp build/lab04/preview.html lab04/preview.html
```

原始基线为 [CoForma 实验 03](https://github.com/kktwo2923-creator/CoForma/tree/c4d9725483d0a9b54cdcba66a4f957bb1ffc8c54)。预览内含 [rp2040js 1.4.4](https://www.npmjs.com/package/rp2040js/v/1.4.4) 的 38 个静态依赖模块（打包时迁移模块引用）和前述实验镜像，页内保留适用的 rp2040js、FreeRTOS 与 Zig 运行支持代码的版权和许可。第三方许可仅适用于各自部分；CoForma 原创部分尚未指定开源许可证。
