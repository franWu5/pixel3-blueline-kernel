# Pixel 3 (blueline) LineageOS 22.2 魔改内核云编译仓库

本仓库使用 **GitHub Actions 免费云端 Linux** 自动编译基于官方 `LineageOS/android_kernel_google_msm-4.9`（`lineage-22.2`）的 Pixel 3 魔改内核，并自动重打包成可直接 `fastboot flash boot` 的 `boot_blueline_spoof.img`。

## 已集成的内核级改动
1. **`/proc/cmdline` 隐身与序列号伪装**（`fs/proc/cmdline.c`）：
   - 强制输出 `androidboot.verifiedbootstate=green`、`androidboot.flash.locked=1`、`androidboot.vbmeta.device_state=locked`。
   - 提供 Root 专用节点 `/proc/hw_spoof_serial`，支持开机或一键改机时动态覆盖 `androidboot.serialno`。
2. **高通 SoC 硬件芯片序列号随机化**（`drivers/soc/qcom/socinfo.c`）：
   - 每次开机自动生成随机 32 位芯片序列号，`/sys/devices/soc0/serial_number` 不再暴露原厂物理芯片号。
3. **UFS / SCSI 存储芯片序列号脱敏**（`drivers/scsi/scsi_sysfs.c`）：
   - 随机化 VPD Page 0x80 单元序列号。
4. **可选集成 `KernelSU-Next (legacy 4.9)`**：
   - 在 Actions 启动时可勾选开关（默认开启）。

## 使用步骤（全程网页点几下即可）
1. 在浏览器打开 https://github.com/login ，点击 **Continue with Google** 用谷歌账号登录。
2. 点击右上角 **+** → **New repository**，仓库名填 `pixel3-blueline-kernel`（选 Private 或 Public 均可），点击 **Create repository**。
3. 在新建仓库页点击 **uploading an existing file**（或本地 `git push`），把本文件夹里的 `.github/workflows/build_blueline_kernel.yml`、`scripts/apply_hw_spoof.py` 和 `README.md` 上传并提交。
   *(注意：网页直接拖拽时确保保留 `.github/workflows/` 与 `scripts/` 目录结构，或者直接在本地用 Git 推送最省事。)*
4. 打开仓库顶部的 **Actions** 标签页 → 左侧选 **Build Pixel 3 (blueline) LineageOS 22.2 Spoof Kernel** → 点击右侧 **Run workflow**。
5. 等待约 **15～20 分钟**编译完成后，点进该次运行记录底部 **Artifacts**，下载 **`pixel3-blueline-los22-spoof-boot.zip`** 解压得到 `boot_blueline_spoof.img`。
6. 将 `boot_blueline_spoof.img` 交给电脑端执行：
   ```bash
   fastboot flash boot boot_blueline_spoof.img
   fastboot reboot
   ```
