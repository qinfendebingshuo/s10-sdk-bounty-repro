# 山猫 S10 SDK 构建优化复现

本仓库对应云深处开源悬赏第 2 题的[真机协测申请帖](https://developer.deeprobotics.cn/community/t/2-s10-sdk/382)。以下数据来自 ARM64 Linux 容器。云深处尚待安排 S10 真机复测。

## 固定版本与改动

- 原版基线是 [DeepRoboticsLab/sdk_deploy@aebe93a](https://github.com/DeepRoboticsLab/sdk_deploy/commit/aebe93a7db39ecfec01af40ba269b8456b733d94)。
- 公开参考是 Qinxing Du（GUANCHAZHE）的 [PR #19](https://github.com/DeepRoboticsLab/sdk_deploy/pull/19)，固定到 [b566bc2](https://github.com/DeepRoboticsLab/sdk_deploy/commit/b566bc2b86de89cd932e765e49beff3617256005)。轻量 SDK、批量 ROSIDL 生成和增益隔离来自该 PR。
- 本次提交的增量改动为 [s10-c-profile.patch](s10-c-profile.patch)。显式启用 `-DDRDDS_S10_C_PROFILE=ON` 时，保留 20 条消息和 1 项服务的定义，生成机载 SDK 使用的 C 绑定。按 `CMAKE_BUILD_PARALLEL_LEVEL` 限制生成工序并发，工作进程结束后释放位置。默认模式继续提供完整 C、C++ 和 Python 绑定。

## 三轮本机复测

同一 ARM64 容器、ROS 2 Humble、GCC 11.4、4 个构建作业、colcon + GNU Make、Release。全量从空构建目录计时，增量保留对应构建目录。每轮在原版和候选做同等修改，腿部第一项 `kp` 从 80 改到 81，`kd` 从 2.0 改到 2.1。

| 三轮中位数 | 原版 | 公开完整参考 | S10 机载 C 配方 | 配方占原版 |
| --- | ---: | ---: | ---: | ---: |
| 干净全量 | 23.500 秒 | 4.721 秒 | 3.532 秒 | 15.03% |
| 仅改 kp/kd 增量 | 14.631 秒 | 0.470 秒 | 0.369 秒 | 2.52% |

三轮各自配对均通过离线数值线。106 个 C 生成及配置文件和 C 类型支持导出符号一致；23 个原版样本通过 C 绑定往返编解码。增量只重编增益文件并链接，三轮实际目标文件内的新值均已核对。完整配方的 106 个 C、106 个 C++ 文件和 21 个 Python 接口另行通过检查。

[逐轮数据与编译命令](results.json) · [原始日志与接口检查](build-evidence.tar.gz) · [文件校验值](SHA256SUMS)

## 复现构建计时

从本仓库目录执行下面的命令。准备阶段需要获取两个上游提交和 ARM64 镜像。编译与计时阶段在无网络容器中进行，镜像固定到 SHA-256 摘要。

```bash
bash prepare.sh
```

脚本创建独立工作目录并记录数据与编译日志。复现结果写到脚本打印的工作目录的 `s10-profile-result.json` 内。在卸载文件或更换机器后，应重新测量原版和候选，不沿用本页数值判断该机器的结果。

## 待机载验收

按[官方题目](https://developer.deeprobotics.cn/community/t/2-10-000-s10-sdk/337)，在同一台 S10 上复测全量与等效改参增量，保持工具链、优化等级、作业数与缓存条件一致，并验证 SDK 必要功能与改参实际生效。当前发布包用于构建与证据复现。

上游许可见 [LICENSE](LICENSE)。

