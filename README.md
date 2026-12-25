# Syncthing Cable Switch

**带着笔记本离开工位时继续同步，回到工位插上网线后优先走直连。**

A Linux companion for Syncthing. It watches a dedicated Ethernet link, prompts a paired peer to reconnect when the link changes, and shows both sides of a shared folder in a Chinese GTK monitor.

适合一台 Windows 电脑写文档、一台 Ubuntu 电脑做实验的场景。两机各有一份本地文件，文件夹路径可以不同。两边同时在线时，Syncthing 负责发现、加密传输和同步。本工具在 Ubuntu 侧通过本机 REST API 工作，无需修改 Syncthing 源码。

```mermaid
flowchart LR
  W["Windows · D:/SharedLab"] <-->|专用网线优先| U["Ubuntu · ~/SharedLab"]
  W <-.-> R["Syncthing 中继"]
  R <-.-> U
  S["网线检测服务"] -->|仅重连指定设备| U
  M["GTK 监视器"] -->|只读进度| U
```

## 为什么做这个工具

一次实测中，拔出 USB 网卡后，Ubuntu 已经看不到网卡，Syncthing 仍把原 TCP 连接显示为已连接。接收计数不再增长，单看连接图标容易误判。另一端显示 100% 时，本机也可能还有很多文件没收完。

- **拔线**。每秒检查网口载波、路由与源地址。链路状态稳定约 2 秒后，如果仍挂着旧有线连接，短暂暂停并恢复指定设备，让 Syncthing 重新选择网络。其他直连可用时，Syncthing 也可能直接使用 Wi-Fi。
- **插线**。先确认目标走指定网卡，再从指定源地址试连对方 TCP 22000。端口就绪才触发一次重连。未就绪时保留当前传输，约 15 秒后再试。
- **看进度**。每 2 秒刷新接收和发送速率、双端剩余字节、待处理和待删除数量。按最近约 30 秒的净进度估算时间。两端报告无待处理项目、本地空闲，连续三次确认后显示完成。速度是设备级的，剩余量是所选文件夹的。
- **使用限制**。重连会短暂影响该设备共享的所有文件夹。工具尊重已有的手动暂停。实际连接路径由 Syncthing 决定，不能保证零中断或指定中继。公共中继只转发数据，两台设备仍须同时在线。

## 从零搭建

### 1. 让两端先完成一次普通同步

从 [Syncthing 官网](https://syncthing.net/downloads/) 安装两端程序并设置登录自启。在各自电脑打开 [本机管理页](http://127.0.0.1:8384)，通过“操作 → 显示 ID”交换设备 ID。仅接受你确认过的设备。

在一台机器上新建发送与接收文件夹，例如 ID 为 `shared-lab`，分享给另一台。另一台接受邀请并指定空目录。第一次先用无关紧要的测试文件验证双向同步。**删除也会传播**，请另外备份原始数据。不要把两个内容冲突的目录直接合并。

### 2. 连接专用网线

两端各自保持原有上网连接。将专用网卡用网线连接，必要时使用 USB 网卡。以下为示例，先确认子网不与现有网络重叠。

| 设置 | Windows | Ubuntu |
|---|---|---|
| 有线 IPv4 | 192.168.77.1/24 | 192.168.77.2/24 |
| 有线网关、DNS | 留空 | 留空 |
| Syncthing 对端地址 | `tcp://192.168.77.2:22000, dynamic` | `tcp://192.168.77.1:22000, dynamic` |

Windows 在专用以太网适配器的 IPv4 属性中填写地址，子网掩码为 `255.255.255.0`。Ubuntu 在有线网络设置中选择手动 IPv4，勾选仅用于该网络的资源，保留 Wi-Fi 默认路由。运行 `ip -br link` 查网卡名。

在两端的 Syncthing 远程设备高级设置中填入表内地址。保留发现和中继。如果防火墙阻止连接，只给专用接口上的对端 IP 放行同步端口 TCP 22000。不要将管理端口 8384 开放给网络。

### 3. 在 Ubuntu 端安装

适用环境为 Ubuntu 22.04、Python 3.10+、systemd 用户会话、iproute2、GTK 3 和 Syncthing 2.2。要求默认本机 HTTP 管理地址及 `~/.local/state/syncthing/config.xml`。使用运行 Syncthing 的普通用户操作。

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 iproute2
mkdir -p ~/.config/syncthing-cable-switch
cp -n config.example.ini ~/.config/syncthing-cable-switch/config.ini
nano ~/.config/syncthing-cable-switch/config.ini
```

填写 Windows 设备 ID、两端共同的文件夹 ID 和实际有线网卡名。若使用其他私有 /24 子网，修改两端地址。配置文件不需要 API 密钥。程序只从本机读取密钥，访问回环地址时禁用代理与重定向。

```bash
/usr/bin/python3 switch.py --check
/usr/bin/python3 monitor.py --check
./install.sh
```

前两条命令为只读检查。安装脚本复制到用户目录，注册并启动后台服务。应用菜单搜索 **Syncthing Cable Switch** 打开监视器。关闭窗口不影响传输。若已有同类重连脚本，请勿同时运行两套。

## 如何确认切换成功

```bash
journalctl --user -fu syncthing-cable-switch
ip route get 192.168.77.1
```

插线后应看到 `cable`，路由应指向有线接口。拔线后可短暂出现 `offline`，随后为 `relay` 或 `other direct`。传输任务存在时还要确认接收字节增长、剩余量下降。排查时先核对设备是否在线、网卡名称和端口，再检查 VPN 分流与防火墙。不要仅凭某一端的百分比关机。

**一次原型实测**。Windows 和 Ubuntu 之间经过中继时，一次短时采样约 3.45 MB/s。使用 USB 千兆网卡直连后，另一次 9 秒采样平均约 24.26 MB/s。插线检测到首次直连用时约 4 秒，期间短暂断开，约 11 秒后恢复直连。文件组成和网络不同，结果不可直接外推。自动拔线回退已做模拟测试，现场拔线后的首次恢复由手动重连完成。

## 测试和停用

```bash
python3 test_switch.py
systemctl --user disable --now syncthing-cable-switch.service
```

测试使用模拟设备，无需真实密钥。第二条命令仅停用本工具，不关闭 Syncthing。若在重连瞬间强制终止服务，请在 Syncthing 中检查设备是否暂停。服务下一次启动会尝试完成自己未结束的恢复操作。

## 相关项目

[Syncthing](https://github.com/syncthing/syncthing) 提供同步引擎和[原生中继回退](https://docs.syncthing.net/users/relaying.html)。[Syncthing Tray](https://github.com/Martchus/syncthingtray) 提供托盘管理和桌面集成。本项目聚焦专用网线热插拔和双端完成度，是独立的第三方工具。
