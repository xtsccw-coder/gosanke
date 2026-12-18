# Third-party notices / 第三方声明

The [MIT license](LICENSE) covers gosanke. The components and services below retain their own terms.

## Windows x64 portable runtime

Only the Windows x64 portable ZIP bundles the [official CPython 3.14.11 embeddable distribution](https://www.python.org/downloads/release/python-31411/). Its Python Software Foundation license and accompanying notices are preserved in `runtime/LICENSE.txt`. The original download URL, SHA-256 digest and packaging change are recorded in `runtime/SOURCE.txt`. The packager adds the application directory to `python314._pth` for the CLI and background jobs. It does not modify the runtime binaries.

Source ZIPs, the source repository and the Python wheel do not bundle that runtime. The scheduler uses the Python standard library. No third-party Python package is required at runtime.

## Optional integrations

Model CLIs, providers, magpie, Git, PowerShell and browsers are external integrations. This distribution does not include their installers, model weights, credentials or subscriptions. Their respective terms, permissions and usage charges apply. Names identify compatible interfaces and do not imply endorsement.

## 中文说明

gosanke 自身采用 [MIT 许可证](LICENSE)。只有 Windows x64 便携包附带 CPython 3.14.11 嵌入版。随包许可及声明见 `runtime/LICENSE.txt`，来源、原始校验值和路径调整见 `runtime/SOURCE.txt`。源码版和 wheel 使用用户安装的 Python。

模型命令行工具、模型服务、magpie、Git、PowerShell 和浏览器均由用户另行准备。软件包不附带模型权重、登录凭据或订阅。接入外部服务时，请确认其使用条款、权限和费用。
