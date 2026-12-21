# 第三方组件

墨读的源码包只包含自制程序及示例。以下依赖由准备脚本从上游下载，各自遵守发布物中的许可和声明。

- [Python](https://www.python.org/downloads/release/python-31314/) 提供 Windows 嵌入运行时。
- [PyMuPDF](https://pypi.org/project/PyMuPDF/2.3/) 用于 PDF 提取、渲染与排版。
- [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b10015) 用于本机运行翻译模型。
- [腾讯 Hy-MT2 1.8B GGUF](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) 提供离线翻译模型。
- [Microsoft WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50) 用于嵌入桌面窗口。构建时下载，授权随构建产物保留。
