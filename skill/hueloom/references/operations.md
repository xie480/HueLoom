# 云端与发布

个人页面 https://chatgpt.com/space/page_fd18c95ea9b481919a791904a4771189 为文本交接点。自动任务 Automation_0de671f6c7dc8191bd31710a3db67a59 默认北京时间 07:00，用户要求改时间时用 automations.update 再 peek 核对。手动探索使用 web 检索抖音、小红书、B 站，补充红果和番茄小说，提供真实链接和日期，标明不可访问来源。按题材机制、主题、受众与历史去重。未配置时只留线索。同步时查重后通过 save 写 proposal，确认后才能创建正式题材。

断线时只能将已明确确认的完整文本计划、工作流版本、组合版本、确认时间和唯一编号写入上述个人页面。不得上传本机资产、参考图、登录信息。恢复时读取页面并与 state、job 比对。优先恢复已有编号。只有可核对计划和版本时才重建待确认项，登记本机编号后再提交。远端回执不确定时停止，查 ComfyUI 历史。同步成功再标记已处理。

Image2 仅接受用户明确指定已保留的原图和本次具体编辑请求。告知需发送给图像编辑工具，确认授权后才读取该图并调用 image_gen 编辑。新文件单独复制到 D:\AIStudio\HueLoom\edits 下的唯一文件名，用 edited 传 ident、filename、instruction，返回新待验收编号。禁止覆盖源图。

发布前读取 release 版本及实际文件。逐项确认账号、平台、标题、文案、顺序、合集、授权、AI 原生声明、时间。通过 check 传 platform 和 account，登录必须用户亲自完成。sau 在 D:\Codex\HueLoom\social-auto-upload\.venv\Scripts 下，PLAYWRIGHT_BROWSERS_PATH 指向 D:\Codex\HueLoom\browsers。抖音使用 douyin-upload Skill。视频按本机 upload-video --help 配合 --declaration、--collection、--schedule。图文命令缺声明时必须转原生页面。小红书和 B 站分别使用 xiaohongshu 与 bilibili 的已授权创作中心。handoff 传 key、rev 获取有序路径及平台入口，只能进行一次。原生页面复核声明和账号后依照用户授权执行。要求人工登录时暂停。失败先核实作品列表，不能盲目重发。实际链接核验后更新 release 版本，记录审核状态和授权的互动数据。
